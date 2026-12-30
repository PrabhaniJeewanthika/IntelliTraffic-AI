from sqlalchemy import select, update
from sqlalchemy.orm import Session
from trafficai.plates import parse

from app.core.database import utcnow
from app.core.errors import Conflict, Unprocessable
from app.models import Fine, User, Vehicle, Violation
from app.models.enums import IdentificationStatus, RegistrationStatus, ReviewStatus
from app.services import audit, fines


def _claim(
    db: Session, violation: Violation, officer: User, status: ReviewStatus, note: str | None
):
    """Only one officer can decide a violation, even if two press at once."""
    changed = db.execute(
        update(Violation)
        .where(Violation.id == violation.id, Violation.review_status == ReviewStatus.PENDING)
        .values(
            review_status=status, reviewed_by=officer.id, reviewed_at=utcnow(), review_note=note
        )
    ).rowcount
    if not changed:
        raise Conflict("Another officer has already reviewed this violation.")
    db.refresh(violation, ["review_status", "reviewed_by", "reviewed_at", "review_note"])


def reject(db: Session, violation: Violation, officer: User, note: str) -> None:
    _claim(db, violation, officer, ReviewStatus.REJECTED, note)
    audit.record(db, officer.id, "violation.rejected", "violation", violation.id, note=note)


def approve(
    db: Session, violation: Violation, officer: User, note: str | None, number: str | None
) -> Fine:
    if number:
        _confirm_vehicle(db, violation, officer, number)
    elif violation.identification_status != IdentificationStatus.REGISTERED:
        raise Unprocessable(
            "Enter the registration number you see in the evidence to approve this."
        )
    _claim(db, violation, officer, ReviewStatus.APPROVED, note)
    fine = fines.issue(db, violation, officer)
    audit.record(db, officer.id, "violation.approved", "violation", violation.id, fine_id=fine.id)
    return fine


def _confirm_vehicle(db: Session, violation: Violation, officer: User, number: str) -> None:
    plate = parse(number)
    if plate is None:
        raise Unprocessable("That is not a valid registration number. Example: WP ABC-1234.")
    vehicle = db.scalar(select(Vehicle).where(Vehicle.registration_number == plate.number))
    if vehicle is None or vehicle.registration_status != RegistrationStatus.REGISTERED:
        raise Unprocessable(f"{plate.number} is not a registered vehicle, so it cannot be fined.")
    audit.record(
        db,
        officer.id,
        "violation.vehicle_confirmed",
        "violation",
        violation.id,
        read_by_ai=violation.plate_text,
        previous_vehicle_id=violation.vehicle_id,
        confirmed=plate.number,
    )
    violation.vehicle = vehicle
    violation.identification_status = IdentificationStatus.REGISTERED
    violation.identification_note = "Number confirmed by an officer."
    db.flush()
