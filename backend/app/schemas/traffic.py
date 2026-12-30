from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator
from trafficai.config import SceneConfig
from trafficai.plates import parse

from app.models.enums import (
    ClaimStatus,
    EvidenceKind,
    IdentificationStatus,
    JobStatus,
    RegistrationStatus,
    ReviewStatus,
    VehicleType,
)
from app.schemas.common import In, Note, Out


def _valid_number(value: str) -> str:
    plate = parse(value)
    if plate is None:
        raise ValueError("Enter a valid registration number, for example WP ABC-1234")
    return str(plate)


class VehicleIn(In):
    registration_number: Annotated[str, Field(max_length=20)]
    vehicle_type: VehicleType

    _number = field_validator("registration_number")(_valid_number)


class VehicleOut(Out):
    id: int
    registration_number: str = Field(validation_alias="display_number")
    vehicle_type: VehicleType
    registration_status: RegistrationStatus


class PersonOut(Out):
    id: int
    full_name: str
    email: str


class ClaimOut(Out):
    id: int
    status: ClaimStatus
    created_at: datetime
    vehicle: VehicleOut
    user: PersonOut


class ClaimDecision(In):
    approve: bool


class ZoneIn(In):
    name: Annotated[str, StringConstraints(min_length=2, max_length=120)]
    speed_limit_kmh: Annotated[int, Field(ge=5, le=150)]


class ZoneOut(Out):
    id: int
    name: str
    speed_limit_kmh: int


class CameraIn(In):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9-]{3,20}$")]
    location: Annotated[str, StringConstraints(min_length=3, max_length=200)]
    latitude: Annotated[float, Field(ge=-90, le=90)] | None = None
    longitude: Annotated[float, Field(ge=-180, le=180)] | None = None
    road_zone_id: int
    is_active: bool = True
    scene: SceneConfig = SceneConfig()


class CameraOut(Out):
    id: int
    code: str
    location: str
    latitude: float | None
    longitude: float | None
    is_active: bool
    road_zone: ZoneOut
    scene: dict[str, Any]


class CameraBrief(Out):
    id: int
    code: str
    location: str


class JobOut(Out):
    id: int
    camera: CameraBrief
    status: JobStatus
    progress: int
    recorded_at: datetime
    created_at: datetime
    finished_at: datetime | None
    summary: dict[str, Any] | None
    error: str | None


class ViolationTypeOut(Out):
    id: int
    code: str
    name: str
    is_enabled: bool


class ViolationTypePatch(In):
    is_enabled: bool


class ViolationOut(Out):
    id: int
    violation_type: ViolationTypeOut
    camera: CameraBrief
    vehicle: VehicleOut | None
    detected_at: datetime
    location: str
    detected_vehicle_type: VehicleType
    confidence_score: float
    plate_text: str | None
    plate_confidence: float | None
    identification_status: IdentificationStatus
    review_status: ReviewStatus


class EvidenceOut(Out):
    id: int
    kind: EvidenceKind
    media_type: str
    size_bytes: int
    frame_seconds: float
    file_hash: str
    purged_at: datetime | None


class ViolationDetail(ViolationOut):
    job_id: int
    identification_note: str | None
    measurements: dict[str, Any]
    model_info: dict[str, Any]
    reviewed_at: datetime | None
    review_note: str | None
    evidence: list[EvidenceOut]


class ReviewIn(In):
    decision: Literal["APPROVE", "REJECT"]
    note: Note | None = None
    registration_number: Annotated[str, Field(max_length=20)] | None = None

    @model_validator(mode="after")
    def _reason(self) -> "ReviewIn":
        if self.decision == "REJECT" and not self.note:
            raise ValueError("Give a reason when you reject a violation")
        return self


class ReviewOut(Out):
    violation: ViolationDetail
    fine_id: int | None
