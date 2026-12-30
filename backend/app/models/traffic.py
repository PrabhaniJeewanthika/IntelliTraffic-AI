from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, BigInt, UTCDateTime, utcnow
from app.models.account import User
from app.models.enums import ClaimStatus, IdentificationStatus, JobStatus, ReviewStatus


class Vehicle(Base):
    """Simulated registry. The number is stored without its province: `ABC-1234`."""

    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    registration_number: Mapped[str] = mapped_column(String(16), unique=True)
    province: Mapped[str | None] = mapped_column(String(2))
    vehicle_type: Mapped[str] = mapped_column(String(20))
    registration_status: Mapped[str] = mapped_column(String(20), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    claims: Mapped[list["VehicleOwner"]] = relationship(back_populates="vehicle")

    @property
    def display_number(self) -> str:
        number = self.registration_number
        return f"{self.province} {number}" if self.province else number


class VehicleOwner(Base):
    """A person's claim to a vehicle. Only a VERIFIED claim can receive a fine."""

    __tablename__ = "vehicle_owners"
    __table_args__ = (UniqueConstraint("vehicle_id", "user_id"),)

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default=ClaimStatus.PENDING, index=True)
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    vehicle: Mapped[Vehicle] = relationship(back_populates="claims")
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class RoadZone(Base):
    __tablename__ = "road_zones"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    speed_limit_kmh: Mapped[int]


class Camera(Base):
    __tablename__ = "cameras"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    location: Mapped[str] = mapped_column(String(200))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    road_zone_id: Mapped[int] = mapped_column(ForeignKey("road_zones.id"), index=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    scene: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    road_zone: Mapped[RoadZone] = relationship(lazy="joined", innerjoin=True)


class ProcessingJob(Base):
    """A video waiting for, or processed by, the detection worker."""

    __tablename__ = "processing_jobs"
    __table_args__ = (Index("ix_processing_jobs_queue", "status", "id"),)

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id"), index=True)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    file_name: Mapped[str] = mapped_column(String(80))
    file_hash: Mapped[str] = mapped_column(String(64))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(20), default=JobStatus.QUEUED)
    progress: Mapped[int] = mapped_column(default=0)
    attempts: Mapped[int] = mapped_column(default=0)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    camera: Mapped[Camera] = relationship()


class ViolationType(Base):
    __tablename__ = "violation_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    is_enabled: Mapped[bool] = mapped_column(default=True)


class Violation(Base):
    __tablename__ = "violations"
    __table_args__ = (
        # A retried job cannot create the same incident twice.
        UniqueConstraint("job_id", "track_id", "violation_type_id"),
        Index("ix_violations_review_queue", "review_status", "detected_at"),
        Index("ix_violations_vehicle_time", "vehicle_id", "detected_at"),
    )

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id"))
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id"), index=True)
    violation_type_id: Mapped[int] = mapped_column(ForeignKey("violation_types.id"), index=True)
    vehicle_id: Mapped[int | None] = mapped_column(ForeignKey("vehicles.id"))
    track_id: Mapped[int]
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    location: Mapped[str] = mapped_column(String(200))
    detected_vehicle_type: Mapped[str] = mapped_column(String(20))
    confidence_score: Mapped[float] = mapped_column(Float)

    # What the model read is never overwritten; corrections go to vehicle_id.
    plate_text: Mapped[str | None] = mapped_column(String(20))
    plate_confidence: Mapped[float | None] = mapped_column(Float)
    identification_status: Mapped[str] = mapped_column(
        String(20), default=IdentificationStatus.UNKNOWN, index=True
    )
    identification_note: Mapped[str | None] = mapped_column(String(200))

    measurements: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    model_info: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    review_status: Mapped[str] = mapped_column(String(20), default=ReviewStatus.PENDING)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    review_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    camera: Mapped[Camera] = relationship()
    violation_type: Mapped[ViolationType] = relationship(lazy="joined", innerjoin=True)
    vehicle: Mapped[Vehicle | None] = relationship()
    evidence: Mapped[list["Evidence"]] = relationship(back_populates="violation")


class Evidence(Base):
    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    violation_id: Mapped[int] = mapped_column(ForeignKey("violations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    media_type: Mapped[str] = mapped_column(String(40))
    storage_name: Mapped[str] = mapped_column(String(80), unique=True)
    file_hash: Mapped[str] = mapped_column(String(64))  # SHA-256 of the original bytes
    size_bytes: Mapped[int]
    frame_seconds: Mapped[float] = mapped_column(Float)
    purged_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    violation: Mapped[Violation] = relationship(back_populates="evidence")
