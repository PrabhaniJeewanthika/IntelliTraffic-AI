"""Mock payments. A payment only succeeds through a signed gateway callback or an
officer's cash receipt, never because a browser says so."""

import secrets

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.core.errors import Conflict, NotFound, Unprocessable
from app.models import Fine, Payment, User
from app.models.enums import FineStatus, PaymentMethod, PaymentStatus
from app.services import audit, fines, notifications


def start_online(db: Session, fine: Fine) -> Payment:
    _require_payable(fine)
    pending = db.scalar(
        select(Payment).where(
            Payment.fine_id == fine.id,
            Payment.status == PaymentStatus.PENDING,
            Payment.method == PaymentMethod.ONLINE,
        )
    )
    if pending:
        return pending
    payment = Payment(
        fine_id=fine.id,
        transaction_reference=f"PAY-{secrets.token_hex(12).upper()}",
        method=PaymentMethod.ONLINE,
        amount=fine.amount,
    )
    db.add(payment)
    db.flush()
    audit.record(db, fine.owner_id, "payment.started", "payment", payment.id, fine_id=fine.id)
    return payment


def settle(db: Session, reference: str, succeeded: bool, amount) -> Payment:
    """Apply a verified gateway result. Repeated callbacks change nothing."""
    payment = db.scalar(select(Payment).where(Payment.transaction_reference == reference))
    if payment is None:
        raise NotFound("Unknown payment.")
    if amount != payment.amount:
        raise Unprocessable("The paid amount does not match the fine.")
    status = PaymentStatus.SUCCESSFUL if succeeded else PaymentStatus.FAILED
    if not _finish(db, payment, status):
        return payment
    fine = payment.fine
    if succeeded and not fines.move(db, fine, (FineStatus.ISSUED,), FineStatus.PAID):
        # Paid at a counter, appealed or cancelled in the meantime.
        refund(db, payment, None, "The fine was no longer payable.")
        return payment
    audit.record(db, None, f"payment.{status.lower()}", "payment", payment.id, fine_id=fine.id)
    if succeeded:
        _thank(db, payment)
    return payment


def record_offline(db: Session, fine: Fine, receipt: str, officer: User) -> Payment:
    if not fines.move(db, fine, (FineStatus.ISSUED,), FineStatus.PAID):
        _require_payable(fine)
        raise Conflict("This fine changed a moment ago. Reload and try again.")
    payment = Payment(
        fine_id=fine.id,
        transaction_reference=f"CASH-{receipt}",
        method=PaymentMethod.OFFLINE,
        amount=fine.amount,
        status=PaymentStatus.SUCCESSFUL,
        completed_at=utcnow(),
        recorded_by=officer.id,
    )
    db.add(payment)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("That receipt number has already been used.") from exc
    payment.fine = fine
    audit.record(db, officer.id, "payment.offline", "payment", payment.id, fine_id=fine.id)
    _thank(db, payment)
    return payment


def refund(db: Session, payment: Payment, actor_id: int | None, reason: str) -> None:
    changed = db.execute(
        update(Payment)
        .where(Payment.id == payment.id, Payment.status == PaymentStatus.SUCCESSFUL)
        .values(status=PaymentStatus.REFUNDED)
    ).rowcount
    if not changed:
        return
    db.refresh(payment, ["status"])
    audit.record(db, actor_id, "payment.refunded", "payment", payment.id, reason=reason)
    notifications.notify(
        db,
        payment.fine.owner,
        "Payment refunded",
        f"LKR {payment.amount:,.2f} for {payment.fine.reference} was refunded. {reason}",
        payment.fine,
    )


def _finish(db: Session, payment: Payment, status: PaymentStatus) -> bool:
    changed = db.execute(
        update(Payment)
        .where(Payment.id == payment.id, Payment.status == PaymentStatus.PENDING)
        .values(status=status, completed_at=utcnow())
    ).rowcount
    db.refresh(payment, ["status", "completed_at"])
    return bool(changed)


def _require_payable(fine: Fine) -> None:
    if fine.status == FineStatus.DISPUTED:
        raise Conflict("This fine is under appeal. You can pay after the decision.")
    if fine.status != FineStatus.ISSUED:
        raise Conflict(f"This fine is already {fine.status.lower()}.")


def _thank(db: Session, payment: Payment) -> None:
    notifications.notify(
        db,
        payment.fine.owner,
        "Payment received",
        f"LKR {payment.amount:,.2f} for {payment.fine.reference} was received. "
        f"Receipt: {payment.transaction_reference}.",
        payment.fine,
    )
