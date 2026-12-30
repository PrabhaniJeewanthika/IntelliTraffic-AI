"""Tests run on SQLite, or on the database in TEST_DATABASE_URL (MySQL in CI)."""

import base64
import os
import tempfile
from datetime import timedelta
from pathlib import Path

_folder = tempfile.TemporaryDirectory(prefix="intellitraffic-", ignore_cleanup_errors=True)
_data = Path(_folder.name)
os.environ.update(
    ENVIRONMENT="test",
    DATABASE_URL=os.environ.get("TEST_DATABASE_URL")
    or f"sqlite:///{(_data / 'test.db').as_posix()}",
    DATA_DIR=str(_data),
    JWT_SECRET="j" * 48,
    EVIDENCE_KEY=base64.b64encode(b"k" * 32).decode(),
    PAYMENT_WEBHOOK_SECRET="w" * 48,
    DETECTOR="synthetic",
    MOCK_GATEWAY_ENABLED="true",
)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402
from trafficai.config import ViolationType as Kind  # noqa: E402
from trafficai.types import (  # noqa: E402
    EvidenceFile,
    PlateReading,
    ProcessingResult,
    ViolationEvent,
)

from app import seed  # noqa: E402
from app.api.overview import clear_summary_cache  # noqa: E402
from app.core.config import BACKEND_DIR  # noqa: E402
from app.core.database import Base, SessionLocal, engine, utcnow  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Camera, ProcessingJob, User  # noqa: E402
from app.services import processing  # noqa: E402

PASSWORD = "correct-horse-battery"
_hash = seed.hash_password(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def schema():
    command.upgrade(Config(BACKEND_DIR / "alembic.ini"), "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def data(schema, monkeypatch):
    # Hashing is slow on purpose; the demo users can share one hash.
    monkeypatch.setattr(seed, "hash_password", lambda _: _hash)
    clear_summary_cache()
    with SessionLocal() as db:
        seed.seed_reference(db)
        seed.seed_demo(db, PASSWORD)
    yield
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


class Api:
    """A signed-in client."""

    def __init__(self, email: str | None = None):
        self.client = TestClient(app)
        if email:
            reply = self.client.post(
                "/api/auth/login", json={"email": f"{email}@demo.example", "password": PASSWORD}
            )
            assert reply.status_code == 200, reply.text
            self.client.headers["Authorization"] = f"Bearer {reply.json()['access_token']}"

    def get(self, path, status=200, **kwargs):
        return self._check(self.client.get(f"/api{path}", **kwargs), status)

    def post(self, path, json=None, status=200, **kwargs):
        return self._check(self.client.post(f"/api{path}", json=json, **kwargs), status)

    def put(self, path, json, status=200):
        return self._check(self.client.put(f"/api{path}", json=json), status)

    def patch(self, path, json, status=200):
        return self._check(self.client.patch(f"/api{path}", json=json), status)

    @staticmethod
    def _check(reply, status):
        assert reply.status_code == status, f"{reply.status_code}: {reply.text[:500]}"
        if reply.content and "json" in reply.headers.get("content-type", ""):
            return reply.json()
        return reply.content


@pytest.fixture
def anonymous():
    return Api()


@pytest.fixture
def admin():
    return Api("admin")


@pytest.fixture
def officer():
    return Api("officer1")


@pytest.fixture
def officer2():
    return Api("officer2")


@pytest.fixture
def owner():
    return Api("owner")


@pytest.fixture
def stranger(anonymous):
    """Another vehicle owner, who must not see the demo owner's data."""
    body = {"email": "stranger@demo.example", "full_name": "Other Owner", "password": PASSWORD}
    anonymous.post("/auth/register", body, status=201)
    return Api("stranger")


@pytest.fixture
def detect(db):
    """Store a violation the way the worker does."""
    counter = iter(range(1, 1000))

    def run(
        number="CAB-1234",
        kind=Kind.OVER_SPEEDING,
        vehicle="CAR",
        confidence=0.95,
        consistent=True,
        speed=72.0,
    ):
        n = next(counter)
        camera = db.scalars(select(Camera)).one()
        uploader = db.scalars(select(User).where(User.email == "officer1@demo.example")).one()
        job = ProcessingJob(
            camera=camera,
            uploaded_by=uploader.id,
            file_name=f"{n}.mp4",
            file_hash=f"{n:064d}",
            recorded_at=utcnow() - timedelta(minutes=5),
        )
        db.add(job)
        db.commit()
        event = ViolationEvent(
            type=kind,
            track_id=1,
            vehicle_type=vehicle,
            seconds=3.0,
            confidence=0.9,
            measurements={"speed_kmh": speed, "speed_limit_kmh": 50.0}
            if kind == Kind.OVER_SPEEDING
            else {},
            plate=PlateReading(number, "WP" if number else None, number, confidence, consistent),
            evidence=[
                EvidenceFile("FRAME", "image/jpeg", b"full frame", 3.0),
                EvidenceFile("ANNOTATED", "image/jpeg", b"annotated", 3.0),
            ],
        )
        result = ProcessingResult([event], {vehicle: 1}, 100, 10.0, 1.0, {}, {"detector": "test"})
        processing.complete(db, job, result, processing.scene_for(db, camera))
        from app.models import Violation

        return db.scalars(select(Violation.id).where(Violation.job_id == job.id)).one()

    return run


@pytest.fixture
def fine_id(detect, officer):
    reply = officer.post(f"/violations/{detect()}/review", {"decision": "APPROVE"})
    return reply["fine_id"]
