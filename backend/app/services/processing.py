"""Job queue in the database and storage of detection results."""

from datetime import timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session
from trafficai.config import SceneConfig
from trafficai.types import ProcessingResult, ViolationEvent

from app.core.config import get_settings
from app.core.database import utcnow
from app.models import Camera, ProcessingJob, Violation, ViolationType
from app.models.enums import EvidenceKind, JobStatus
from app.services import audit, evidence
from app.services.identification import identify

STALE_AFTER = timedelta(minutes=5)
MAX_ATTEMPTS = 3


def claim_next(db: Session) -> ProcessingJob | None:
    """Take the oldest waiting job. Also picks up jobs whose worker has died."""
    now = utcnow()
    available = or_(
        ProcessingJob.status == JobStatus.QUEUED,
        (ProcessingJob.status == JobStatus.PROCESSING)
        & (ProcessingJob.heartbeat_at < now - STALE_AFTER),
    )
    for job_id in db.scalars(
        select(ProcessingJob.id).where(available).order_by(ProcessingJob.id).limit(5)
    ).all():
        changed = db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id, available)
            .values(
                status=JobStatus.PROCESSING,
                heartbeat_at=now,
                attempts=ProcessingJob.attempts + 1,
                progress=0,
            )
        ).rowcount
        db.commit()
        if changed:
            job = db.get(ProcessingJob, job_id, populate_existing=True)
            if job and job.attempts > MAX_ATTEMPTS:
                fail(db, job, "Processing stopped unexpectedly several times.")
                continue
            return job
    return None


def heartbeat(db: Session, job: ProcessingJob, progress: float) -> None:
    db.execute(
        update(ProcessingJob)
        .where(ProcessingJob.id == job.id)
        .values(progress=int(progress * 100), heartbeat_at=utcnow())
    )
    db.commit()


def scene_for(db: Session, camera: Camera) -> SceneConfig:
    """The camera's scene with the zone's speed limit and the enabled types."""
    scene = SceneConfig.model_validate(camera.scene)
    enabled = set(db.scalars(select(ViolationType.code).where(ViolationType.is_enabled.is_(True))))
    return scene.model_copy(
        update={
            "speed_limit_kmh": float(camera.road_zone.speed_limit_kmh),
            "enabled": [t for t in scene.enabled if t in enabled],
        }
    )


def complete(db: Session, job: ProcessingJob, result: ProcessingResult, scene: SceneConfig) -> int:
    """Store all violations of a job in one transaction, or none of them."""
    types = {t.code: t for t in db.scalars(select(ViolationType))}
    known = {
        (track, kind)
        for track, kind in db.execute(
            select(Violation.track_id, Violation.violation_type_id).where(
                Violation.job_id == job.id
            )
        )
    }
    stored: list = []
    try:
        for event in result.events:
            kind = types[event.type]
            if (event.track_id, kind.id) in known:
                continue
            violation = _to_violation(db, job, event, kind, result, scene)
            for item in event.evidence:
                record = evidence.store(
                    EvidenceKind(item.kind), item.media_type, item.data, item.seconds
                )
                stored.append(record)
                violation.evidence.append(record)
            db.add(violation)
            db.flush()
            audit.record(
                db,
                None,
                "violation.detected",
                "violation",
                violation.id,
                type=event.type,
                evidence_sha256=[e.file_hash for e in violation.evidence],
            )
        job.status = JobStatus.COMPLETED
        job.progress = 100
        job.finished_at = utcnow()
        job.error = None
        job.summary = {
            "vehicles": result.vehicles,
            "violations": len(result.events),
            "frames_processed": result.frames_processed,
            "video_seconds": result.video_seconds,
            "processing_seconds": result.processing_seconds,
            "modules": result.modules,
            "models": result.model_info,
        }
        db.commit()
    except BaseException:
        db.rollback()
        evidence.discard(stored)
        raise
    remove_upload(job)
    return len(result.events)


def _to_violation(
    db: Session,
    job: ProcessingJob,
    event: ViolationEvent,
    kind: ViolationType,
    result: ProcessingResult,
    scene: SceneConfig,
) -> Violation:
    plate = event.plate
    match = identify(db, plate.number, plate.confidence, plate.consistent, event.vehicle_type)
    text = f"{plate.province} {plate.number}" if plate.province and plate.number else plate.number
    return Violation(
        job_id=job.id,
        camera_id=job.camera_id,
        violation_type=kind,
        vehicle=match.vehicle,
        track_id=event.track_id,
        detected_at=job.recorded_at + timedelta(seconds=event.seconds),
        location=job.camera.location,
        detected_vehicle_type=event.vehicle_type,
        confidence_score=event.confidence,
        plate_text=text or plate.raw_text,
        plate_confidence=plate.confidence or None,
        identification_status=match.status,
        identification_note=match.note,
        measurements=event.measurements,
        # Kept with the case, so it can be explained after the camera is changed.
        model_info={**result.model_info, "scene": scene.model_dump(mode="json")},
    )


def fail(db: Session, job: ProcessingJob, message: str) -> None:
    job.status = JobStatus.FAILED
    job.error = message[:300]
    job.finished_at = utcnow()
    audit.record(db, None, "video.failed", "processing_job", job.id, error=message)
    db.commit()
    remove_upload(job)


def remove_upload(job: ProcessingJob) -> None:
    """The full video is personal data that is no longer needed."""
    (get_settings().upload_dir / job.file_name).unlink(missing_ok=True)
