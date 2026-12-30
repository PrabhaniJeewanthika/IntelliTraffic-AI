"""Reference data every installation needs, plus optional demo records."""

import secrets
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session
from trafficai.config import ViolationType as Kind

from app.core.security import hash_password
from app.models import (
    AuditHead,
    Camera,
    FineRule,
    RoadZone,
    Role,
    User,
    Vehicle,
    VehicleOwner,
    ViolationType,
)
from app.models.enums import ClaimStatus, RegistrationStatus, RoleName, VehicleType

ROLES = {
    RoleName.ADMIN: "Manages users, cameras, settings and rules",
    RoleName.OFFICER: "Reviews evidence, issues fines and decides appeals",
    RoleName.OWNER: "Sees own fines, pays and appeals",
}
TYPES = {
    Kind.OVER_SPEEDING: "Over-speeding",
    Kind.RED_LIGHT: "Red light violation",
    Kind.WRONG_WAY: "Wrong-way driving",
    Kind.NO_HELMET: "Riding without a helmet",
    Kind.NO_SEAT_BELT: "Driving without a seat belt",
    Kind.ILLEGAL_PARKING: "Illegal parking",
    Kind.PHONE_USE: "Phone use while driving",
    Kind.LANE_VIOLATION: "Lane violation",
}
# Placeholder amounts for the prototype, not the legal ones. An administrator
# has to replace them with amounts approved by the authority.
RULES = {
    Kind.OVER_SPEEDING: {0: 3000, 20: 5000, 30: 10000, 50: 15000},
    Kind.RED_LIGHT: {0: 5000},
    Kind.WRONG_WAY: {0: 5000},
    Kind.NO_HELMET: {0: 2000},
    Kind.NO_SEAT_BELT: {0: 2000},
    Kind.ILLEGAL_PARKING: {0: 1500},
    Kind.PHONE_USE: {0: 3000},
    Kind.LANE_VIOLATION: {0: 2000},
}


def seed_reference(db: Session) -> None:
    if db.get(AuditHead, 1) is None:
        db.add(AuditHead(id=1, sequence=0, last_hash="0" * 64))
    roles = set(db.scalars(select(Role.name)))
    db.add_all(Role(name=n, description=d) for n, d in ROLES.items() if n not in roles)
    types = set(db.scalars(select(ViolationType.code)))
    for code, name in TYPES.items():
        if code not in types:
            kind = ViolationType(code=code, name=name)
            db.add(kind)
            for excess, amount in RULES[code].items():
                db.add(FineRule(violation_type=kind, min_excess_kmh=excess, amount=Decimal(amount)))
    db.commit()


def create_user(db: Session, email: str, name: str, role: RoleName, password: str) -> User:
    user = User(
        email=email.lower(),
        full_name=name,
        password_hash=hash_password(password),
        role=db.scalars(select(Role).where(Role.name == role)).one(),
    )
    db.add(user)
    return user


DEMO_USERS = (
    ("admin@demo.example", "Demo Administrator", RoleName.ADMIN),
    ("officer1@demo.example", "Demo Officer One", RoleName.OFFICER),
    ("officer2@demo.example", "Demo Officer Two", RoleName.OFFICER),
    ("owner@demo.example", "Demo Vehicle Owner", RoleName.OWNER),
)
# The bus is missing on purpose, to show an unregistered vehicle.
DEMO_VEHICLES = (
    ("WP", "CAB-1234", VehicleType.CAR),
    ("WP", "BFG-4321", VehicleType.MOTORCYCLE),
    ("CP", "KX-9087", VehicleType.CAR),
)


def seed_demo(db: Session, password: str | None = None) -> str | None:
    """Add demo accounts and a camera for the drawn demo video.

    Returns the shared password, or None when the demo data already exists.
    """
    from trafficai.synthetic import DEMO_SCENE

    if db.scalar(select(User.id).where(User.email == DEMO_USERS[0][0])):
        return None
    password = password or secrets.token_urlsafe(12)
    users = [create_user(db, email, name, role, password) for email, name, role in DEMO_USERS]
    for province, number, kind in DEMO_VEHICLES:
        vehicle = Vehicle(
            registration_number=number,
            province=province,
            vehicle_type=kind,
            registration_status=RegistrationStatus.REGISTERED,
        )
        db.add(VehicleOwner(vehicle=vehicle, user=users[-1], status=ClaimStatus.VERIFIED))
    db.add(
        Camera(
            code="CAM-DEMO",
            location="Demo junction (computer-drawn)",
            road_zone=RoadZone(name="Demo road", speed_limit_kmh=50),
            scene=DEMO_SCENE.model_dump(mode="json"),
        )
    )
    db.commit()
    return password
