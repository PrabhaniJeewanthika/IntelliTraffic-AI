from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.core.errors import Conflict, Forbidden
from app.models import Appeal, Fine, Payment, User
from app.models.enums import AppealStatus, FineStatus, PaymentStatus
from app.services import audit, fines, notifications, payments


def submit(db: Session, fine: Fine, reason: str) -> Appeal:
    if fine.status == FineStatus.CANCELLED:
        raise Conflict("This fine was cancelled, so there is nothing to appeal.")
    appeal = Appeal(fine_id=fine.id, reason=reason)
    db.add(appeal)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("You have already appealed this fine.") from exc
    # A paid fine stays paid during the appeal and is refunded if it succeeds.
    fines.move(db, fine, (FineStatus.ISSUED,), FineStatus.DISPUTED)
    audit.record(db, fine.owner_id, "appeal.submitted", "appeal", appeal.id, fine_id=fine.id)
    return appeal


def decide(db: Session, appeal: Appeal, officer: User, accept: bool, note: str) -> None:
    fine = appeal.fine
    if fine.violation.reviewed_by == officer.id:
        raise Forbidden("You approved this violation, so another officer must decide the appeal.")
    status = AppealStatus.ACCEPTED if accept else AppealStatus.REJECTED
    changed = db.execute(
        update(Appeal)
        .where(Appeal.id == appeal.id, Appeal.status == AppealStatus.OPEN)
        .values(status=status, decision_note=note, decided_by=officer.id, decided_at=utcnow())
    ).rowcount
    if not changed:
        raise Conflict("This appeal has already been decided.")
    if accept:
        fines.move(
            db,
            fine,
            (FineStatus.ISSUED, FineStatus.DISPUTED, FineStatus.PAID),
            FineStatus.CANCELLED,
        )
        for payment in db.scalars(
            select(Payment).where(
                Payment.fine_id == fine.id, Payment.status == PaymentStatus.SUCCESSFUL
            )
        ):
            payments.refund(db, payment, officer.id, "Your appeal was accepted.")
    else:
        fines.move(db, fine, (FineStatus.DISPUTED,), FineStatus.ISSUED)
    audit.record(
        db, officer.id, f"appeal.{status.lower()}", "appeal", appeal.id, fine_id=fine.id, note=note
    )
    outcome = "accepted and the fine was cancelled" if accept else "not accepted"
    notifications.notify(
        db,
        fine.owner,
        f"Appeal decision for {fine.reference}",
        f"Your appeal was {outcome}. Officer's note: {note}",
        fine,
    )
    db.refresh(appeal)
