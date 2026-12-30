"""Users, violation types, fine rules and the audit trail."""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Admin, Db, Staff
from app.core import security
from app.core.errors import Conflict, NotFound
from app.models import AuditLog, FineRule, Role, User, ViolationType
from app.models.enums import RoleName
from app.schemas.account import AuditCheck, AuditOut, StaffIn, UserOut, UserPatch
from app.schemas.common import Limit, Offset, Page
from app.schemas.fines import RuleIn, RuleOut, RulePatch
from app.schemas.traffic import ViolationTypeOut, ViolationTypePatch
from app.services import audit, auth

router = APIRouter(tags=["administration"])


@router.get("/users")
def list_users(
    _: Admin,
    db: Db,
    role: RoleName | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[UserOut]:
    query = select(User).join(Role)
    if role:
        query = query.where(Role.name == role)
    if q:
        query = query.where(
            User.email.contains(q, autoescape=True) | User.full_name.contains(q, autoescape=True)
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(User.id.desc()).limit(limit).offset(offset))
    return Page(items=[UserOut.model_validate(u) for u in rows], total=total)


@router.post("/users", status_code=201)
def create_user(body: StaffIn, admin: Admin, db: Db) -> UserOut:
    role = db.scalars(select(Role).where(Role.name == body.role)).one()
    user = User(
        email=body.email,
        full_name=body.full_name,
        phone=body.phone,
        password_hash=security.hash_password(body.password),
        role=role,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("An account with this email already exists.") from exc
    audit.record(db, admin.id, "user.created", "user", user.id, role=body.role)
    db.commit()
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, admin: Admin, db: Db) -> UserOut:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found.")
    if user.id == admin.id:
        raise Conflict("You cannot disable your own account.")
    user.is_active = body.is_active
    if not body.is_active:
        auth.end_all_sessions(db, user.id)
    audit.record(db, admin.id, "user.updated", "user", user.id, is_active=body.is_active)
    db.commit()
    return UserOut.model_validate(user)


@router.get("/violation-types")
def list_types(_: Staff, db: Db) -> list[ViolationTypeOut]:
    return [ViolationTypeOut.model_validate(t) for t in db.scalars(select(ViolationType))]


@router.patch("/violation-types/{type_id}")
def update_type(type_id: int, body: ViolationTypePatch, admin: Admin, db: Db) -> ViolationTypeOut:
    item = db.get(ViolationType, type_id)
    if item is None:
        raise NotFound("Violation type not found.")
    item.is_enabled = body.is_enabled
    audit.record(db, admin.id, "violation_type.updated", "violation_type", item.id, **vars(body))
    db.commit()
    return ViolationTypeOut.model_validate(item)


@router.get("/fine-rules")
def list_rules(_: Staff, db: Db) -> list[RuleOut]:
    rows = db.scalars(
        select(FineRule).order_by(FineRule.violation_type_id, FineRule.min_excess_kmh)
    )
    return [RuleOut.model_validate(r) for r in rows]


@router.post("/fine-rules", status_code=201)
def create_rule(body: RuleIn, admin: Admin, db: Db) -> RuleOut:
    if db.get(ViolationType, body.violation_type_id) is None:
        raise NotFound("Violation type not found.")
    rule = FineRule(**body.model_dump())
    db.add(rule)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("A rule for this violation and speed band already exists.") from exc
    audit.record(db, admin.id, "fine_rule.created", "fine_rule", rule.id, **body.model_dump())
    db.commit()
    return RuleOut.model_validate(rule)


@router.patch("/fine-rules/{rule_id}")
def update_rule(rule_id: int, body: RulePatch, admin: Admin, db: Db) -> RuleOut:
    rule = db.get(FineRule, rule_id)
    if rule is None:
        raise NotFound("Fine rule not found.")
    changes = body.model_dump(exclude_none=True)
    before = {key: getattr(rule, key) for key in changes}
    for key, value in changes.items():
        setattr(rule, key, value)
    audit.record(
        db, admin.id, "fine_rule.updated", "fine_rule", rule.id, before=before, after=changes
    )
    db.commit()
    return RuleOut.model_validate(rule)


@router.get("/audit-logs")
def list_audit(
    _: Admin,
    db: Db,
    action: Annotated[str | None, Query(max_length=60)] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AuditOut]:
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action.startswith(action, autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(AuditLog.sequence.desc()).limit(limit).offset(offset))
    return Page(items=[AuditOut.model_validate(r) for r in rows], total=total)


@router.get("/audit-logs/verify")
def verify_audit(_: Admin, db: Db) -> AuditCheck:
    intact, checked, broken = audit.verify_chain(db)
    return AuditCheck(intact=intact, entries_checked=checked, first_broken=broken)
