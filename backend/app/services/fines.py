from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import utcnow
from app.core.errors import Conflict, Unprocessable
from app.models import Fine, FineRule, User, VehicleOwner, Violation
from app.models.enums import ClaimStatus, FineStatus
from app.services import audit, notifications


def local_time(value):
    return value.astimezone(ZoneInfo(get_settings().local_timezone))


def verified_owner(db: Session, vehicle_id: int) -> User | None:
    return db.scalar(
        select(User)
        .join(VehicleOwner, VehicleOwner.user_id == User.id)
        .where(VehicleOwner.vehicle_id == vehicle_id, VehicleOwner.status == ClaimStatus.VERIFIED)
    )


def find_rule(db: Session, violation: Violation) -> FineRule:
    measured = violation.measurements
    excess = measured.get("speed_kmh", 0) - measured.get("speed_limit_kmh", 0)
    rule = db.scalar(
        select(FineRule)
        .where(
            FineRule.violation_type_id == violation.violation_type_id,
            FineRule.is_active.is_(True),
            FineRule.min_excess_kmh <= max(excess, 0),
        )
        .order_by(FineRule.min_excess_kmh.desc())
        .limit(1)
    )
    if rule is None:
        raise Unprocessable(
            "There is no active fine rule for this violation. Ask an administrator."
        )
    return rule


def issue(db: Session, violation: Violation, officer: User) -> Fine:
    assert violation.vehicle is not None  # noqa: S101 - checked by the caller
    owner = verified_owner(db, violation.vehicle.id)
    if owner is None:
        raise Unprocessable("This vehicle has no verified owner, so a fine cannot be issued.")
    if owner.id == officer.id:
        raise Conflict("You cannot review a violation by your own vehicle.")
    rule = find_rule(db, violation)
    now = utcnow()
    fine = Fine(
        violation_id=violation.id,
        owner_id=owner.id,
        amount=rule.amount,
        issued_at=now,
        due_date=local_time(now).date() + timedelta(days=get_settings().fine_due_days),
    )
    db.add(fine)
    db.flush()
    fine.reference = f"TF-{local_time(now).year}-{fine.id:06d}"
    fine.violation, fine.owner = violation, owner
    audit.record(
        db, officer.id, "fine.issued", "fine", fine.id, amount=rule.amount, rule_id=rule.id
    )
    send_notice(db, fine)
    return fine


def send_notice(db: Session, fine: Fine) -> None:
    violation = fine.violation
    vehicle = violation.vehicle.display_number if violation.vehicle else "-"
    when = local_time(violation.detected_at).strftime("%d/%m/%Y %H:%M")
    notifications.notify(
        db,
        fine.owner,
        f"Traffic fine {fine.reference}",
        f"A traffic violation was recorded for your vehicle {vehicle}.\n"
        f"Violation: {violation.violation_type.name}\n"
        f"Location: {violation.location}\n"
        f"Date: {when}\n"
        f"Amount: LKR {fine.amount:,.2f}, due {fine.due_date:%d/%m/%Y}\n"
        "Sign in to IntelliTraffic AI to see the evidence, pay or appeal.",
        fine,
    )


def move(db: Session, fine: Fine, allowed: tuple[FineStatus, ...], new: FineStatus) -> bool:
    """Change status only if it is still one of `allowed`. Safe under concurrency."""
    changed = db.execute(
        update(Fine).where(Fine.id == fine.id, Fine.status.in_(allowed)).values(status=new)
    ).rowcount
    db.refresh(fine, ["status"])
    return bool(changed)
