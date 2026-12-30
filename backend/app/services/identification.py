"""Decide which registered vehicle, if any, a plate reading belongs to.

The safe answer is always "not sure": a wrong match could fine an innocent owner.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Vehicle
from app.models.enums import IdentificationStatus, RegistrationStatus

MIN_CONFIDENCE = 0.80


@dataclass(slots=True)
class Identification:
    status: IdentificationStatus
    vehicle: Vehicle | None = None
    note: str | None = None


def identify(
    db: Session, number: str | None, confidence: float, consistent: bool, vehicle_type: str
) -> Identification:
    if number is None:
        return Identification(IdentificationStatus.UNKNOWN, note="No valid number could be read.")
    if not consistent:
        return Identification(
            IdentificationStatus.SUSPICIOUS, note="Frames disagree about the number."
        )
    if confidence < MIN_CONFIDENCE:
        return Identification(
            IdentificationStatus.SUSPICIOUS, note="The number was read with low confidence."
        )
    vehicle = db.scalar(select(Vehicle).where(Vehicle.registration_number == number))
    if vehicle is None or vehicle.registration_status != RegistrationStatus.REGISTERED:
        return Identification(
            IdentificationStatus.UNREGISTERED, note="The number is not in the registry."
        )
    if vehicle.vehicle_type != vehicle_type:
        return Identification(
            IdentificationStatus.SUSPICIOUS,
            note=f"Registered as {vehicle.vehicle_type}, but the camera saw {vehicle_type}.",
        )
    return Identification(IdentificationStatus.REGISTERED, vehicle)
