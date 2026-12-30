from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from trafficai.plates import parse

from app.api.deps import CurrentUser, Db, Owner, Staff
from app.core.errors import Conflict, NotFound
from app.models import Vehicle, VehicleOwner
from app.models.enums import ClaimStatus, RegistrationStatus, RoleName
from app.schemas.common import Limit, Offset, Page
from app.schemas.traffic import ClaimDecision, ClaimOut, VehicleIn
from app.services import audit, notifications

router = APIRouter(prefix="/vehicles", tags=["vehicles"])
MAX_PENDING_CLAIMS = 10


@router.get("")
def list_vehicles(
    user: CurrentUser,
    db: Db,
    status: ClaimStatus | None = None,
    q: Annotated[str | None, Query(max_length=20)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[ClaimOut]:
    """Owners see their own vehicles; staff see every ownership record."""
    query = select(VehicleOwner).join(VehicleOwner.vehicle)
    if user.role_name == RoleName.OWNER:
        query = query.where(VehicleOwner.user_id == user.id)
    if status:
        query = query.where(VehicleOwner.status == status)
    if q:
        query = query.where(Vehicle.registration_number.contains(q.upper(), autoescape=True))
    total = (
        db.scalar(
            select(func.count()).select_from(query.with_only_columns(VehicleOwner.id).subquery())
        )
        or 0
    )
    rows = db.scalars(
        query.options(joinedload(VehicleOwner.vehicle), joinedload(VehicleOwner.user))
        .order_by(VehicleOwner.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return Page(items=[ClaimOut.model_validate(r) for r in rows], total=total)


@router.post("", status_code=201)
def add_vehicle(body: VehicleIn, owner: Owner, db: Db) -> ClaimOut:
    """Ask to be recorded as the owner. An officer has to verify it first."""
    pending = db.scalar(
        select(func.count(VehicleOwner.id)).where(
            VehicleOwner.user_id == owner.id, VehicleOwner.status == ClaimStatus.PENDING
        )
    )
    if (pending or 0) >= MAX_PENDING_CLAIMS:
        raise Conflict("You have too many vehicles waiting for verification.")
    plate = parse(body.registration_number)
    assert plate is not None  # noqa: S101 - guaranteed by VehicleIn
    try:
        vehicle = db.scalar(select(Vehicle).where(Vehicle.registration_number == plate.number))
        if vehicle is None:
            vehicle = Vehicle(
                registration_number=plate.number,
                province=plate.province,
                vehicle_type=body.vehicle_type,
                registration_status=RegistrationStatus.UNREGISTERED,
            )
            db.add(vehicle)
            db.flush()
        claim = VehicleOwner(vehicle=vehicle, user=owner)
        db.add(claim)
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("You have already added this vehicle.") from exc
    audit.record(db, owner.id, "vehicle.claimed", "vehicle", vehicle.id)
    db.commit()
    return ClaimOut.model_validate(claim)


@router.post("/claims/{claim_id}/decision")
def decide_claim(claim_id: int, body: ClaimDecision, staff: Staff, db: Db) -> ClaimOut:
    claim = db.get(VehicleOwner, claim_id)
    if claim is None:
        raise NotFound("Ownership request not found.")
    status = ClaimStatus.VERIFIED if body.approve else ClaimStatus.REJECTED
    changed = db.execute(
        update(VehicleOwner)
        .where(VehicleOwner.id == claim.id, VehicleOwner.status == ClaimStatus.PENDING)
        .values(status=status, verified_by=staff.id)
    ).rowcount
    if not changed:
        raise Conflict("This request has already been decided.")
    if body.approve:
        # One verified owner at a time: a new one ends the previous ownership.
        db.execute(
            update(VehicleOwner)
            .where(
                VehicleOwner.vehicle_id == claim.vehicle_id,
                VehicleOwner.id != claim.id,
                VehicleOwner.status == ClaimStatus.VERIFIED,
            )
            .values(status=ClaimStatus.ENDED)
        )
        claim.vehicle.registration_status = RegistrationStatus.REGISTERED
    db.refresh(claim)
    audit.record(db, staff.id, f"vehicle.claim_{status.lower()}", "vehicle", claim.vehicle_id)
    result = "verified" if body.approve else "not accepted"
    notifications.notify(
        db,
        claim.user,
        "Vehicle ownership",
        f"Your ownership of {claim.vehicle.display_number} was {result}.",
    )
    db.commit()
    return ClaimOut.model_validate(claim)
