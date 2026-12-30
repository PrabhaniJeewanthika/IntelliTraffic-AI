from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from app.api.deps import CurrentUser, Db, Officer
from app.core.errors import NotFound
from app.models import Evidence, Fine, User, Violation, ViolationType
from app.models.enums import IdentificationStatus, ReviewStatus, RoleName
from app.schemas.common import Limit, Offset, Page
from app.schemas.traffic import ReviewIn, ReviewOut, ViolationDetail, ViolationOut
from app.services import audit, evidence, violations

router = APIRouter(tags=["violations"])


def _visible_to(user: User):
    """Owners only see violations that led to a fine in their own name."""
    query = select(Violation)
    if user.role_name == RoleName.OWNER:
        query = query.join(Fine, Fine.violation_id == Violation.id).where(Fine.owner_id == user.id)
    return query


def _get(db: Db, user: User, violation_id: int) -> Violation:
    item = db.scalar(
        _visible_to(user)
        .where(Violation.id == violation_id)
        .options(
            joinedload(Violation.camera),
            joinedload(Violation.vehicle),
            selectinload(Violation.evidence),
        )
    )
    if item is None:
        raise NotFound("Violation not found.")
    return item


def _detail(item: Violation, user: User) -> ViolationDetail:
    detail = ViolationDetail.model_validate(item)
    if user.role_name == RoleName.OWNER:
        detail.evidence = [e for e in detail.evidence if e.kind in evidence.OWNER_KINDS]
        detail.review_note = None  # internal to the police
        detail.identification_note = None
    return detail


@router.get("/violations")
def list_violations(
    user: CurrentUser,
    db: Db,
    review_status: ReviewStatus | None = None,
    identification_status: IdentificationStatus | None = None,
    type_code: Annotated[str | None, Query(max_length=30)] = None,
    camera_id: int | None = None,
    job_id: int | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[ViolationOut]:
    query = _visible_to(user)
    filters = {
        Violation.review_status: review_status,
        Violation.identification_status: identification_status,
        Violation.camera_id: camera_id,
        Violation.job_id: job_id,
    }
    for column, value in filters.items():
        if value is not None:
            query = query.where(column == value)
    if type_code:
        query = query.where(
            Violation.violation_type_id
            == select(ViolationType.id).where(ViolationType.code == type_code).scalar_subquery()
        )
    total = db.scalar(
        select(func.count()).select_from(query.with_only_columns(Violation.id).subquery())
    )
    rows = db.scalars(
        query.options(joinedload(Violation.camera), joinedload(Violation.vehicle))
        .order_by(Violation.detected_at.desc(), Violation.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return Page(items=[ViolationOut.model_validate(v) for v in rows], total=total or 0)


@router.get("/violations/{violation_id}")
def get_violation(violation_id: int, user: CurrentUser, db: Db) -> ViolationDetail:
    return _detail(_get(db, user, violation_id), user)


@router.post("/violations/{violation_id}/review")
def review_violation(violation_id: int, body: ReviewIn, officer: Officer, db: Db) -> ReviewOut:
    item = _get(db, officer, violation_id)
    fine_id = None
    if body.decision == "APPROVE":
        fine_id = violations.approve(db, item, officer, body.note, body.registration_number).id
    else:
        violations.reject(db, item, officer, body.note or "")
    db.commit()
    return ReviewOut(violation=_detail(item, officer), fine_id=fine_id)


@router.get("/evidence/{evidence_id}/file", response_class=Response)
def get_evidence_file(evidence_id: int, user: CurrentUser, db: Db) -> Response:
    item = db.get(Evidence, evidence_id)
    if item is None or (user.role_name == RoleName.OWNER and item.kind not in evidence.OWNER_KINDS):
        raise NotFound("Evidence not found.")
    _get(db, user, item.violation_id)
    data = evidence.load(item)
    audit.record(db, user.id, "evidence.viewed", "evidence", item.id)
    db.commit()
    return Response(data, media_type=item.media_type)
