from dataclasses import dataclass, field
from typing import Any

import numpy as np

from trafficai.config import ViolationType

VEHICLE_LABELS = frozenset({"CAR", "MOTORCYCLE", "BUS", "TRUCK", "THREE_WHEELER", "BICYCLE"})


@dataclass(slots=True)
class Detection:
    box: np.ndarray  # x1, y1, x2, y2 in pixels
    score: float
    label: str


@dataclass(slots=True)
class PlateReading:
    number: str | None = None
    province: str | None = None
    raw_text: str | None = None
    confidence: float = 0.0
    consistent: bool = True


@dataclass(slots=True)
class EvidenceFile:
    kind: str
    media_type: str
    data: bytes
    seconds: float


@dataclass(slots=True)
class ViolationEvent:
    type: ViolationType
    track_id: int
    vehicle_type: str
    seconds: float
    confidence: float
    measurements: dict[str, Any] = field(default_factory=dict)
    plate: PlateReading = field(default_factory=PlateReading)
    evidence: list[EvidenceFile] = field(default_factory=list)


@dataclass(slots=True)
class ProcessingResult:
    events: list[ViolationEvent]
    vehicles: dict[str, int]
    frames_processed: int
    video_seconds: float
    processing_seconds: float
    modules: dict[str, str]  # violation type -> "active" or why it did not run
    model_info: dict[str, Any]
