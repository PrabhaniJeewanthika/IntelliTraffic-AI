import json
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, Db, Officer, Owner
from app.core import security
from app.core.config import get_settings
from app.core.database import utcnow
from app.core.errors import Conflict, Forbidden, NotFound, Unprocessable
from app.models import Appeal, Fine, Payment, User, Violation
from app.models.enums import AppealStatus, FineStatus, PaymentStatus, RoleName
from app.schemas.common import Limit, Offset, Page
from app.schemas.fines import (
    AppealBrief,
    AppealDecision,
    AppealIn,
    AppealOut,
    FineDetail,
    FineOut,
    GatewayResult,
    OfflinePaymentIn,
    PaymentIn,
    PaymentOut,
    WebhookIn,
)
from app.services import appeals, audit, fines, payments, receipts

router = APIRouter()

_FINE_LOADS = (
    joinedload(Fine.owner),
    joinedload(Fine.violation).joinedload(Violation.vehicle),
)


def _count(db: Db, query, column) -> int:
    return (
        db.scalar(select(func.count()).select_from(query.with_only_columns(column).subquery())) or 0
    )


def _get_fine(db: Db, user: User, fine_id: int) -> Fine:
    query = (
        select(Fine).where(Fine.id == fine_id).options(*_FINE_LOADS, selectinload(Fine.payments))
    )
    if user.role_name == RoleName.OWNER:
        query = query.where(Fine.owner_id == user.id)
    fine = db.scalar(query)
    if fine is None:
        raise NotFound("Fine not found.")
    return fine


def _get_payment(db: Db, user: User, payment_id: int) -> Payment:
    query = select(Payment).join(Fine).where(Payment.id == payment_id)
    if user.role_name == RoleName.OWNER:
        query = query.where(Fine.owner_id == user.id)
    payment = db.scalar(query)
    if payment is None:
        raise NotFound("Payment not found.")
    return payment


# Fines -----------------------------------------------------------------------


@router.get("/fines", tags=["fines"])
def list_fines(
    user: CurrentUser,
    db: Db,
    status: FineStatus | None = None,
    reference: Annotated[str | None, Query(max_length=24)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[FineOut]:
    query = select(Fine)
    if user.role_name == RoleName.OWNER:
        query = query.where(Fine.owner_id == user.id)
    if status:
        query = query.where(Fine.status == status)
    if reference:
        query = query.where(Fine.reference == reference.strip().upper())
    total = _count(db, query, Fine.id)
    rows = db.scalars(
        query.options(*_FINE_LOADS).order_by(Fine.id.desc()).limit(limit).offset(offset)
    )
    return Page(items=[FineOut.model_validate(f) for f in rows], total=total)


@router.get("/fines/{fine_id}", tags=["fines"])
def get_fine(fine_id: int, user: CurrentUser, db: Db) -> FineDetail:
    fine = _get_fine(db, user, fine_id)
    detail = FineDetail.model_validate(fine)
    appeal = db.scalar(select(Appeal).where(Appeal.fine_id == fine.id))
    detail.appeal = AppealBrief.model_validate(appeal) if appeal else None
    return detail


@router.post("/fines/{fine_id}/notify", status_code=202, tags=["fines"])
def notify_owner(fine_id: int, officer: Officer, db: Db) -> FineOut:
    fine = _get_fine(db, officer, fine_id)
    if fine.status != FineStatus.ISSUED:
        raise Conflict("Reminders can only be sent for unpaid fines.")
    fines.send_notice(db, fine)
    audit.record(db, officer.id, "fine.reminder", "fine", fine.id)
    db.commit()
    return FineOut.model_validate(fine)


# Payments --------------------------------------------------------------------


@router.get("/payments", tags=["payments"])
def list_payments(
    user: CurrentUser, db: Db, limit: Limit = 20, offset: Offset = 0
) -> Page[PaymentOut]:
    query = select(Payment).join(Fine)
    if user.role_name == RoleName.OWNER:
        query = query.where(Fine.owner_id == user.id)
    total = _count(db, query, Payment.id)
    rows = db.scalars(query.order_by(Payment.id.desc()).limit(limit).offset(offset))
    return Page(items=[PaymentOut.model_validate(p) for p in rows], total=total)


@router.post("/payments", status_code=201, tags=["payments"])
def start_payment(body: PaymentIn, owner: Owner, db: Db) -> PaymentOut:
    payment = payments.start_online(db, _get_fine(db, owner, body.fine_id))
    db.commit()
    return PaymentOut.model_validate(payment)


@router.post("/payments/offline", status_code=201, tags=["payments"])
def record_offline(body: OfflinePaymentIn, officer: Officer, db: Db) -> PaymentOut:
    fine = _get_fine(db, officer, body.fine_id)
    payment = payments.record_offline(db, fine, body.receipt_number.upper(), officer)
    db.commit()
    return PaymentOut.model_validate(payment)


@router.post("/payments/webhook", tags=["payments"])
async def payment_webhook(
    request: Request,
    db: Db,
    x_timestamp: Annotated[str, Header(max_length=20)],
    x_signature: Annotated[str, Header(max_length=64)],
) -> PaymentOut:
    """Called by the payment gateway. Only correctly signed, recent calls count."""
    body = await request.body()
    return await run_in_threadpool(_apply_webhook, db, x_timestamp, x_signature, body)


def _apply_webhook(db: Db, timestamp: str, signature: str, body: bytes) -> PaymentOut:
    if not security.verify_webhook(timestamp, body, signature):
        raise Forbidden("The signature is not valid.")
    try:
        data = WebhookIn.model_validate_json(body)
    except ValidationError as exc:
        raise Unprocessable("The payment message is not valid.") from exc
    payment = payments.settle(
        db, data.transaction_reference, data.status == "SUCCESSFUL", data.amount
    )
    db.commit()
    return PaymentOut.model_validate(payment)


@router.post("/payments/{payment_id}/simulate", tags=["payments"])
def simulate_gateway(payment_id: int, body: GatewayResult, owner: Owner, db: Db) -> PaymentOut:
    """Stands in for the gateway's own page. It signs a message like a real
    gateway would and sends it down the same path as the webhook."""
    if not get_settings().mock_gateway_enabled:
        raise NotFound("Not found.")
    payment = _get_payment(db, owner, payment_id)
    message = json.dumps(
        {
            "transaction_reference": payment.transaction_reference,
            "status": body.outcome,
            "amount": str(payment.amount),
        }
    ).encode()
    timestamp = str(int(utcnow().timestamp()))
    return _apply_webhook(db, timestamp, security.sign_webhook(timestamp, message), message)


@router.get("/payments/{payment_id}", tags=["payments"])
def get_payment(payment_id: int, user: CurrentUser, db: Db) -> PaymentOut:
    return PaymentOut.model_validate(_get_payment(db, user, payment_id))


@router.get("/payments/{payment_id}/receipt", response_class=Response, tags=["payments"])
def get_receipt(payment_id: int, user: CurrentUser, db: Db) -> Response:
    payment = _get_payment(db, user, payment_id)
    if payment.status not in (PaymentStatus.SUCCESSFUL, PaymentStatus.REFUNDED):
        raise Conflict("There is no receipt until the payment succeeds.")
    return Response(
        receipts.build(payment),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="receipt-{payment.id}.pdf"'},
    )


# Appeals ---------------------------------------------------------------------


@router.get("/appeals", tags=["appeals"])
def list_appeals(
    user: CurrentUser,
    db: Db,
    status: AppealStatus | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[AppealOut]:
    query = select(Appeal).join(Fine)
    if user.role_name == RoleName.OWNER:
        query = query.where(Fine.owner_id == user.id)
    if status:
        query = query.where(Appeal.status == status)
    total = _count(db, query, Appeal.id)
    rows = db.scalars(
        query.options(
            joinedload(Appeal.fine).joinedload(Fine.owner),
            joinedload(Appeal.fine).joinedload(Fine.violation).joinedload(Violation.vehicle),
        )
        .order_by(Appeal.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return Page(items=[AppealOut.model_validate(a) for a in rows], total=total)


@router.post("/appeals", status_code=201, tags=["appeals"])
def submit_appeal(body: AppealIn, owner: Owner, db: Db) -> AppealOut:
    appeal = appeals.submit(db, _get_fine(db, owner, body.fine_id), body.reason)
    db.commit()
    return AppealOut.model_validate(appeal)


@router.post("/appeals/{appeal_id}/decision", tags=["appeals"])
def decide_appeal(appeal_id: int, body: AppealDecision, officer: Officer, db: Db) -> AppealOut:
    appeal = db.get(Appeal, appeal_id)
    if appeal is None:
        raise NotFound("Appeal not found.")
    appeals.decide(db, appeal, officer, body.accept, body.note)
    db.commit()
    return AppealOut.model_validate(appeal)
