"""Notifications inbox, dashboard summary and health check."""

import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select, text, update

from app.api.deps import CurrentUser, Db, Staff
from app.core.database import utcnow
from app.models import Appeal, Camera, Fine, Notification, ProcessingJob, Violation, ViolationType
from app.models.enums import AppealStatus, Channel, FineStatus, JobStatus
from app.schemas.common import Limit, Offset, Page
from app.schemas.fines import NotificationOut
from app.services.fines import local_time

router = APIRouter()


@router.get("/health", tags=["system"])
def health(db: Db) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/notifications", tags=["notifications"])
def list_notifications(
    user: CurrentUser, db: Db, limit: Limit = 20, offset: Offset = 0
) -> Page[NotificationOut]:
    query = select(Notification).where(
        Notification.user_id == user.id, Notification.channel == Channel.IN_APP
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Notification.id.desc()).limit(limit).offset(offset))
    return Page(items=[NotificationOut.model_validate(n) for n in rows], total=total)


@router.post("/notifications/read", status_code=204, tags=["notifications"])
def mark_read(user: CurrentUser, db: Db) -> None:
    db.execute(
        update(Notification)
        .where(
            Notification.user_id == user.id,
            Notification.channel == Channel.IN_APP,
            Notification.read_at.is_(None),
        )
        .values(read_at=utcnow())
    )
    db.commit()


class CameraCount(BaseModel):
    code: str
    location: str
    is_active: bool
    violations: int


class TypeCount(BaseModel):
    code: str
    name: str
    count: int


class DayCount(BaseModel):
    day: str
    count: int


class Summary(BaseModel):
    violations_total: int
    reviews: dict[str, int]
    identification: dict[str, int]
    fines: dict[str, int]
    amount_paid: Decimal
    amount_outstanding: Decimal
    open_appeals: int
    active_jobs: int
    by_type: list[TypeCount]
    by_camera: list[CameraCount]
    by_day: list[DayCount]


_CACHE_SECONDS = 10.0
_cache: tuple[float, Summary] | None = None
_cache_lock = threading.Lock()


@router.get("/reports/summary", tags=["reports"])
def summary(_: Staff, db: Db) -> Summary:
    """Shared by every open dashboard, so it is computed at most every 10 s."""
    global _cache
    with _cache_lock:
        if _cache and time.monotonic() - _cache[0] < _CACHE_SECONDS:
            return _cache[1]
        result = _build_summary(db)
        _cache = (time.monotonic(), result)
        return result


def clear_summary_cache() -> None:
    global _cache
    _cache = None


def _grouped(db: Db, column: Any) -> dict[str, int]:
    return {k: n for k, n in db.execute(select(column, func.count()).group_by(column))}


def _build_summary(db: Db) -> Summary:
    reviews = _grouped(db, Violation.review_status)
    amounts = {
        status: total
        for status, total in db.execute(
            select(Fine.status, func.sum(Fine.amount)).group_by(Fine.status)
        )
    }
    types = db.execute(
        select(ViolationType.code, ViolationType.name, func.count(Violation.id))
        .outerjoin(Violation)
        .group_by(ViolationType.id, ViolationType.code, ViolationType.name)
        .order_by(func.count(Violation.id).desc(), ViolationType.id)
    )
    cameras = db.execute(
        select(Camera.code, Camera.location, Camera.is_active, func.count(Violation.id))
        .outerjoin(Violation)
        .group_by(Camera.id, Camera.code, Camera.location, Camera.is_active)
        .order_by(func.count(Violation.id).desc(), Camera.code)
        .limit(20)
    )

    # Days are local days, so timestamps are grouped here rather than in SQL.
    today = local_time(utcnow()).date()
    first = today - timedelta(days=13)
    since = datetime(first.year, first.month, first.day, tzinfo=UTC) - timedelta(days=1)
    days = {(first + timedelta(days=i)).isoformat(): 0 for i in range(14)}
    for detected, count in db.execute(
        select(Violation.detected_at, func.count())
        .where(Violation.detected_at >= since)
        .group_by(Violation.detected_at)
    ):
        key = local_time(detected).date().isoformat()
        if key in days:
            days[key] += count

    return Summary(
        violations_total=sum(reviews.values()),
        reviews=reviews,
        identification=_grouped(db, Violation.identification_status),
        fines=_grouped(db, Fine.status),
        amount_paid=amounts.get(FineStatus.PAID) or Decimal(0),
        amount_outstanding=(amounts.get(FineStatus.ISSUED) or Decimal(0))
        + (amounts.get(FineStatus.DISPUTED) or Decimal(0)),
        open_appeals=db.scalar(
            select(func.count(Appeal.id)).where(Appeal.status == AppealStatus.OPEN)
        )
        or 0,
        active_jobs=db.scalar(
            select(func.count(ProcessingJob.id)).where(
                ProcessingJob.status.in_([JobStatus.QUEUED, JobStatus.PROCESSING])
            )
        )
        or 0,
        by_type=[TypeCount(code=c, name=n, count=k) for c, n, k in types],
        by_camera=[
            CameraCount(code=c, location=loc, is_active=a, violations=n) for c, loc, a, n in cameras
        ],
        by_day=[DayCount(day=d, count=n) for d, n in days.items()],
    )
