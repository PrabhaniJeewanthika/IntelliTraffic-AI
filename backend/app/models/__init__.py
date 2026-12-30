"""Importing this package registers every table on `Base.metadata`."""

from app.models.account import AuditHead, AuditLog, RefreshToken, Role, User
from app.models.fines import Appeal, Fine, FineRule, Notification, Payment
from app.models.traffic import (
    Camera,
    Evidence,
    ProcessingJob,
    RoadZone,
    Vehicle,
    VehicleOwner,
    Violation,
    ViolationType,
)

__all__ = [
    "Appeal",
    "AuditHead",
    "AuditLog",
    "Camera",
    "Evidence",
    "Fine",
    "FineRule",
    "Notification",
    "Payment",
    "ProcessingJob",
    "RefreshToken",
    "RoadZone",
    "Role",
    "User",
    "Vehicle",
    "VehicleOwner",
    "Violation",
    "ViolationType",
]
