from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Admin, Db, Staff
from app.core.errors import Conflict, NotFound
from app.models import Camera, RoadZone
from app.schemas.traffic import CameraIn, CameraOut, ZoneIn, ZoneOut
from app.services import audit

router = APIRouter(tags=["cameras"])


@router.get("/road-zones")
def list_zones(_: Staff, db: Db) -> list[ZoneOut]:
    return [ZoneOut.model_validate(z) for z in db.scalars(select(RoadZone).order_by(RoadZone.name))]


@router.post("/road-zones", status_code=201)
def create_zone(body: ZoneIn, admin: Admin, db: Db) -> ZoneOut:
    return _save_zone(db, admin.id, RoadZone(), body, "road_zone.created")


@router.put("/road-zones/{zone_id}")
def update_zone(zone_id: int, body: ZoneIn, admin: Admin, db: Db) -> ZoneOut:
    zone = db.get(RoadZone, zone_id)
    if zone is None:
        raise NotFound("Road zone not found.")
    return _save_zone(db, admin.id, zone, body, "road_zone.updated")


def _save_zone(db: Db, admin_id: int, zone: RoadZone, body: ZoneIn, action: str) -> ZoneOut:
    zone.name, zone.speed_limit_kmh = body.name, body.speed_limit_kmh
    db.add(zone)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("A road zone with this name already exists.") from exc
    audit.record(db, admin_id, action, "road_zone", zone.id, **body.model_dump())
    db.commit()
    return ZoneOut.model_validate(zone)


@router.get("/cameras")
def list_cameras(_: Staff, db: Db) -> list[CameraOut]:
    return [CameraOut.model_validate(c) for c in db.scalars(select(Camera).order_by(Camera.code))]


@router.post("/cameras", status_code=201)
def create_camera(body: CameraIn, admin: Admin, db: Db) -> CameraOut:
    return _save_camera(db, admin.id, Camera(), body, "camera.created")


@router.put("/cameras/{camera_id}")
def update_camera(camera_id: int, body: CameraIn, admin: Admin, db: Db) -> CameraOut:
    camera = db.get(Camera, camera_id)
    if camera is None:
        raise NotFound("Camera not found.")
    return _save_camera(db, admin.id, camera, body, "camera.updated")


def _save_camera(db: Db, admin_id: int, camera: Camera, body: CameraIn, action: str) -> CameraOut:
    zone = db.get(RoadZone, body.road_zone_id)
    if zone is None:
        raise NotFound("Road zone not found.")
    for key, value in body.model_dump(mode="json", exclude={"road_zone_id"}).items():
        setattr(camera, key, value)
    camera.road_zone = zone
    db.add(camera)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("A camera with this code already exists.") from exc
    # The scene decides what counts as a violation, so every change is recorded.
    audit.record(db, admin_id, action, "camera", camera.id, **body.model_dump(mode="json"))
    db.commit()
    return CameraOut.model_validate(camera)
