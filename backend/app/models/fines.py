from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, BigInt, UTCDateTime, utcnow
from app.models.account import User
from app.models.enums import AppealStatus, DeliveryStatus, FineStatus, PaymentStatus
from app.models.traffic import Violation, ViolationType

Money = Numeric(10, 2)


class FineRule(Base):
    """Amount for a violation. For speeding, the band with the highest matching
    `min_excess_kmh` wins."""

    __tablename__ = "fine_rules"
    __table_args__ = (
        UniqueConstraint("violation_type_id", "min_excess_kmh"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    violation_type_id: Mapped[int] = mapped_column(ForeignKey("violation_types.id"))
    min_excess_kmh: Mapped[int] = mapped_column(default=0)
    amount: Mapped[Decimal] = mapped_column(Money)
    is_active: Mapped[bool] = mapped_column(default=True)

    violation_type: Mapped[ViolationType] = relationship(lazy="joined", innerjoin=True)


class Fine(Base):
    __tablename__ = "fines"
    __table_args__ = (Index("ix_fines_owner_status", "owner_id", "status"),)

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    reference: Mapped[str | None] = mapped_column(String(24), unique=True)
    violation_id: Mapped[int] = mapped_column(ForeignKey("violations.id"), unique=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    amount: Mapped[Decimal] = mapped_column(Money)  # copied: later rule changes do not apply
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default=FineStatus.ISSUED, index=True)

    violation: Mapped[Violation] = relationship()
    owner: Mapped[User] = relationship()
    payments: Mapped[list["Payment"]] = relationship(back_populates="fine")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    fine_id: Mapped[int] = mapped_column(ForeignKey("fines.id"), index=True)
    transaction_reference: Mapped[str] = mapped_column(String(40), unique=True)
    method: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(20), default=PaymentStatus.PENDING, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    fine: Mapped[Fine] = relationship(back_populates="payments")


class Notification(Base):
    """Also the outbox: the worker delivers rows that are still QUEUED."""

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_inbox", "user_id", "channel", "id"),
        Index("ix_notifications_outbox", "status", "id"),
    )

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    fine_id: Mapped[int | None] = mapped_column(ForeignKey("fines.id"))
    channel: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(20), default=DeliveryStatus.QUEUED)
    attempts: Mapped[int] = mapped_column(default=0)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    user: Mapped[User] = relationship()


class Appeal(Base):
    __tablename__ = "appeals"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True)
    fine_id: Mapped[int] = mapped_column(ForeignKey("fines.id"), unique=True)
    reason: Mapped[str] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(20), default=AppealStatus.OPEN, index=True)
    decision_note: Mapped[str | None] = mapped_column(String(1000))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    fine: Mapped[Fine] = relationship()
