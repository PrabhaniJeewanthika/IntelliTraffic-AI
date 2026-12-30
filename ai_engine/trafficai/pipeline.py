"""Video in, violations with evidence out."""

import time
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from trafficai import __version__
from trafficai.anpr import PlateReader, VehicleShots
from trafficai.attributes import build_attribute_rules
from trafficai.config import SceneConfig, ViolationType
from trafficai.detectors import Detector
from trafficai.evidence import ClipRecorder, annotate, jpeg
from trafficai.rules import Finding, build_rules
from trafficai.signals import SignalMonitor
from trafficai.tracker import ByteTracker, Track
from trafficai.types import EvidenceFile, PlateReading, ProcessingResult, ViolationEvent

MAX_PIXELS = 3840 * 2160


class VideoError(ValueError):
    """The video cannot be processed. The message is safe to show to users."""


@dataclass(slots=True)
class Engine:
    detector: Detector
    plate_reader: PlateReader | None = None
    attribute_models: dict[ViolationType, Detector] = field(default_factory=dict)
    target_fps: float = 12.0
    batch_size: int = 4
    max_minutes: float = 20.0

    def process(
        self,
        video: Path | str,
        scene: SceneConfig,
        on_progress: Callable[[float], None] | None = None,
    ) -> ProcessingResult:
        started = time.perf_counter()
        source = cv2.VideoCapture(str(video))
        try:
            run = _Run(self, source, scene)
            for batch in run.batches():
                detections = self.detector.detect([frame for _, frame in batch])
                for (seconds, frame), found in zip(batch, detections, strict=True):
                    run.step(frame, seconds, found)
                if on_progress:
                    on_progress(min(batch[-1][0] / run.duration, 0.99))
            run.finish()
        finally:
            source.release()
        return ProcessingResult(
            events=run.events,
            vehicles=dict(Counter(run.vehicles.values())),
            frames_processed=run.frames,
            video_seconds=round(run.duration, 2),
            processing_seconds=round(time.perf_counter() - started, 2),
            modules=run.modules,
            model_info={
                "engine": __version__,
                "detector": self.detector.name,
                "text_reader": self.plate_reader.reader.name if self.plate_reader else None,
                "attribute_models": {k: m.name for k, m in self.attribute_models.items()},
                "processed_fps": round(run.fps, 2),
            },
        )


class _Run:
    """State for one video."""

    def __init__(self, engine: Engine, source: cv2.VideoCapture, scene: SceneConfig) -> None:
        if not source.isOpened():
            raise VideoError("The video could not be opened.")
        width = int(source.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(source.get(cv2.CAP_PROP_FRAME_HEIGHT))
        source_fps = source.get(cv2.CAP_PROP_FPS)
        frame_count = source.get(cv2.CAP_PROP_FRAME_COUNT)
        if width < 64 or height < 64 or width * height > MAX_PIXELS:
            raise VideoError("The video size is not supported. The largest size is 4K.")
        if not 1 <= source_fps <= 240:
            # Speed depends on the frame rate, so a wrong one must not be used.
            raise VideoError("The video has no valid frame rate.")
        self.duration = max(frame_count / source_fps, 1 / source_fps)
        self.max_seconds = engine.max_minutes * 60
        if self.duration > self.max_seconds:
            raise VideoError(f"The video is longer than {engine.max_minutes:g} minutes.")

        self.engine = engine
        self.source = source
        self.source_fps = source_fps
        self.stride = max(round(source_fps / engine.target_fps), 1)
        self.fps = source_fps / self.stride

        self.signal = SignalMonitor()
        self.roi = None
        if scene.signal_roi:
            x1, y1, x2, y2 = scene.signal_roi
            self.roi = (
                slice(int(y1 * height), max(int(y2 * height), int(y1 * height) + 1)),
                slice(int(x1 * width), max(int(x2 * width), int(x1 * width) + 1)),
            )
        self.rules, modules = build_rules(scene, width, height, self.signal)
        self.attributes, more = build_attribute_rules(scene, engine.attribute_models)
        self.modules = {str(k): v for k, v in {**modules, **more}.items()}

        self.tracker = ByteTracker()
        self.shots = VehicleShots()
        self.clips = ClipRecorder(self.fps)
        self.events: list[ViolationEvent] = []
        self.waiting: dict[int, list[ViolationEvent]] = {}
        self.done: set[tuple[int, ViolationType]] = set()
        self.vehicles: dict[int, str] = {}
        self.active: set[int] = set()
        self.frames = 0

    def batches(self) -> Iterator[list[tuple[float, np.ndarray]]]:
        batch: list[tuple[float, np.ndarray]] = []
        index = 0
        # Skipped frames are grabbed but not decoded, which saves most of the work.
        while self.source.grab():
            if index % self.stride == 0:
                seconds = index / self.source_fps
                if seconds > self.max_seconds:
                    raise VideoError("The video is longer than its header says.")
                ok, frame = self.source.retrieve()
                if ok:
                    batch.append((seconds, frame))
                if len(batch) == self.engine.batch_size:
                    yield batch
                    batch = []
            index += 1
        if batch:
            yield batch
        if index == 0:
            raise VideoError("The video has no readable frames.")

    def step(self, frame: np.ndarray, seconds: float, detections: list) -> None:
        self.frames += 1
        if self.roi:
            self.signal.update(frame[self.roi], seconds)
        self.clips.add_frame(frame, seconds)
        tracks = self.tracker.update(detections, seconds)
        for track in tracks:
            self.vehicles[track.id] = track.label
            self.active.add(track.id)
            if self.engine.plate_reader:
                self.shots.add(track.id, frame, track.box)
            for rule in self.rules:
                if (track.id, rule.type) not in self.done:
                    self._report(
                        rule.type, track, tracks, frame, seconds, rule.check(track, seconds)
                    )
            for rule in self.attributes:
                if (track.id, rule.type) not in self.done:
                    finding = rule.check(track, seconds, frame)
                    self._report(rule.type, track, tracks, frame, seconds, finding)
        self._release_finished_tracks()

    def _report(
        self,
        kind: ViolationType,
        track: Track,
        tracks: list[Track],
        frame: np.ndarray,
        seconds: float,
        finding: Finding | None,
    ) -> None:
        if finding is None:
            return
        self.done.add((track.id, kind))
        x1, y1, x2, y2 = (max(int(v), 0) for v in track.box)
        others = [t.box for t in tracks if t is not track]
        caption = f"{kind.replace('_', ' ').title()}  {seconds:.1f}s"
        event = ViolationEvent(
            type=kind,
            track_id=track.id,
            vehicle_type=track.label,
            seconds=round(seconds, 2),
            confidence=round(track.score * finding.confidence, 4),
            measurements=finding.measurements,
            evidence=[
                EvidenceFile("FRAME", "image/jpeg", jpeg(frame), seconds),
                EvidenceFile(
                    "ANNOTATED",
                    "image/jpeg",
                    jpeg(annotate(frame, track.box, others, caption)),
                    seconds,
                ),
                EvidenceFile("VEHICLE", "image/jpeg", jpeg(frame[y1:y2, x1:x2]), seconds),
            ],
        )
        self.clips.start(event.evidence, seconds)
        self.events.append(event)
        self.waiting.setdefault(track.id, []).append(event)

    def _release_finished_tracks(self) -> None:
        """Read plates once a vehicle has left, when its best pictures are known."""
        alive = {t.id for t in self.tracker.tracks}
        for track_id in self.active - alive:
            self._release(track_id)

    def _release(self, track_id: int) -> None:
        self.active.discard(track_id)
        events = self.waiting.pop(track_id, [])
        if events and self.engine.plate_reader:
            reading, picture = self.engine.plate_reader.read(self.shots.best(track_id))
            self._attach(events, reading, picture)
        self.shots.drop(track_id)

    @staticmethod
    def _attach(
        events: list[ViolationEvent], reading: PlateReading, picture: np.ndarray | None
    ) -> None:
        for event in events:
            event.plate = reading
            if picture is not None:
                event.evidence.append(
                    EvidenceFile("PLATE", "image/jpeg", jpeg(picture, 95), event.seconds)
                )

    def finish(self) -> None:
        for track_id in list(self.active):
            self._release(track_id)
        self.clips.close()
