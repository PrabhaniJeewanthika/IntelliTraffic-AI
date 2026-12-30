"""Detection worker: `python -m app.worker`.

Runs next to the API as its own process, so video processing never slows down
web requests. Several workers can share one database.
"""

import argparse
import logging
import signal
import threading
import time

from sqlalchemy.orm import Session
from trafficai.anpr import PaddleTextReader, PlateReader
from trafficai.attributes import VIOLATION_LABELS
from trafficai.config import ViolationType
from trafficai.detectors import load_yolo
from trafficai.pipeline import Engine, VideoError
from trafficai.synthetic import SyntheticDetector

from app.core.config import Settings, get_settings
from app.core.database import SessionLocal
from app.models import ProcessingJob
from app.services import evidence, notifications, processing

log = logging.getLogger("worker")
IDLE_SECONDS = 1.0
PURGE_EVERY_SECONDS = 3600
HEARTBEAT_SECONDS = 2.0


def build_engine(settings: Settings) -> Engine:
    """Models are loaded once and kept, because loading takes seconds."""
    if settings.detector == "synthetic":
        if settings.is_production:
            raise SystemExit("The synthetic detector is for the demo video only.")
        detector = SyntheticDetector()
    else:
        try:
            detector = load_yolo(settings.yolo_weights)
        except FileNotFoundError as exc:
            raise SystemExit(f"{exc}\nSee docs/MODELS.md, or set DETECTOR=synthetic.") from exc
    plate_detector = None
    if settings.plate_weights:
        names = ("plate", "license-plate", "license_plate", "number-plate", "number_plate")
        plate_detector = load_yolo(settings.plate_weights, dict.fromkeys(names, "PLATE"))
    paths = {
        ViolationType.NO_HELMET: settings.helmet_weights,
        ViolationType.NO_SEAT_BELT: settings.seat_belt_weights,
        ViolationType.PHONE_USE: settings.phone_weights,
    }
    return Engine(
        detector=detector,
        plate_reader=PlateReader(PaddleTextReader(), plate_detector),
        attribute_models={
            kind: load_yolo(path, dict.fromkeys(VIOLATION_LABELS[kind], kind))
            for kind, path in paths.items()
            if path
        },
        target_fps=settings.target_fps,
        max_minutes=settings.max_video_minutes,
    )


def run_job(db: Session, engine: Engine, job: ProcessingJob) -> None:
    last_beat = 0.0

    def progress(value: float) -> None:
        nonlocal last_beat
        if time.monotonic() - last_beat >= HEARTBEAT_SECONDS:
            processing.heartbeat(db, job, value)
            last_beat = time.monotonic()

    try:
        scene = processing.scene_for(db, job.camera)
        result = engine.process(get_settings().upload_dir / job.file_name, scene, progress)
        found = processing.complete(db, job, result, scene)
        log.info("job %s: %s violations in %.1fs", job.id, found, result.processing_seconds)
    except VideoError as exc:
        db.rollback()
        processing.fail(db, job, str(exc))
    except Exception:
        log.exception("job %s failed", job.id)
        db.rollback()
        processing.fail(db, job, "The video could not be processed. Check the worker log.")


def run_once(engine: Engine) -> bool:
    """Do one round of work. Returns False when there was nothing to do."""
    with SessionLocal() as db:
        sent = notifications.deliver_queued(db)
        job = processing.claim_next(db)
        if job:
            run_job(db, engine, job)
    return bool(sent or job)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="stop when the queue is empty")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())

    engine = build_engine(get_settings())
    log.info("ready, detector: %s", engine.detector.name)
    next_purge = 0.0
    while not stop.is_set():
        busy = False
        try:
            busy = run_once(engine)
            if time.monotonic() >= next_purge:
                with SessionLocal() as db:
                    while evidence.purge_expired(db):
                        pass
                next_purge = time.monotonic() + PURGE_EVERY_SECONDS
        except Exception:
            # Usually the database restarting. Keep the worker alive and retry.
            log.exception("worker round failed")
            stop.wait(5)
        if args.once and not busy:
            break
        if not busy:
            stop.wait(IDLE_SECONDS)


if __name__ == "__main__":
    main()
