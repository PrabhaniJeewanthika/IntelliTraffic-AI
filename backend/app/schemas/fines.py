from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.models.enums import (
    AppealStatus,
    Channel,
    DeliveryStatus,
    FineStatus,
    PaymentMethod,
    PaymentStatus,
)
from app.schemas.common import In, Note, Out
from app.schemas.traffic import PersonOut, VehicleOut, ViolationTypeOut


class RuleIn(In):
    violation_type_id: int
    min_excess_kmh: Annotated[int, Field(ge=0, le=200)] = 0
    amount: Annotated[Decimal, Field(gt=0, le=1_000_000, decimal_places=2)]


class RulePatch(In):
    amount: Annotated[Decimal, Field(gt=0, le=1_000_000, decimal_places=2)] | None = None
    is_active: bool | None = None


class RuleOut(Out):
    id: int
    violation_type: ViolationTypeOut
    min_excess_kmh: int
    amount: Decimal
    is_active: bool


class FineViolation(Out):
    id: int
    violation_type: ViolationTypeOut
    vehicle: VehicleOut | None
    detected_at: datetime
    location: str


class PaymentOut(Out):
    id: int
    fine_id: int
    transaction_reference: str
    method: PaymentMethod
    amount: Decimal
    status: PaymentStatus
    created_at: datetime
    completed_at: datetime | None


class FineOut(Out):
    id: int
    reference: str
    amount: Decimal
    issued_at: datetime
    due_date: date
    status: FineStatus
    violation: FineViolation
    owner: PersonOut


class AppealIn(In):
    fine_id: int
    reason: Annotated[str, StringConstraints(min_length=20, max_length=2000)]


class AppealDecision(In):
    accept: bool
    note: Note


class AppealOut(Out):
    id: int
    reason: str
    status: AppealStatus
    decision_note: str | None
    decided_at: datetime | None
    created_at: datetime
    fine: FineOut


class AppealBrief(Out):
    id: int
    reason: str
    status: AppealStatus
    decision_note: str | None
    created_at: datetime


class FineDetail(FineOut):
    payments: list[PaymentOut]
    appeal: AppealBrief | None = None


class PaymentIn(In):
    fine_id: int


class OfflinePaymentIn(In):
    fine_id: int
    receipt_number: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9/-]{3,30}$")]


class GatewayResult(In):
    outcome: Literal["SUCCESSFUL", "FAILED"]


class WebhookIn(In):
    transaction_reference: Annotated[str, Field(max_length=40)]
    status: Literal["SUCCESSFUL", "FAILED"]
    amount: Decimal


class NotificationOut(Out):
    id: int
    fine_id: int | None
    title: str
    body: str
    read_at: datetime | None
    created_at: datetime


class DeliveryOut(Out):
    id: int
    channel: Channel
    status: DeliveryStatus
    title: str
    created_at: datetime
