"""Upload, detection and review with the real engine on the drawn video."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update
from trafficai.pipeline import VideoError
from trafficai.synthetic import write_video

from app import worker
from app.core.config import get_settings
from app.core.database import utcnow
from app.models import Camera, ProcessingJob
from app.services import processing


def upload(api, db, content, name="video.mp4", status=202, **fields):
    camera = db.scalars(select(Camera.id)).one()
    data = {"camera_id": str(camera), **fields}
    return api.post("/ai/process-video", data=data, files={"video": (name, content)}, status=status)


def files():
    folder = get_settings().upload_dir
    return list(folder.iterdir()) if folder.exists() else []


FAKE = b"\0\0\0\x18ftypmp42" + b"\0" * 500


def test_upload_is_checked(db, officer, owner, anonymous):
    upload(anonymous, db, FAKE, status=401)
    upload(owner, db, FAKE, status=403)
    upload(officer, db, b"#EXTM3U\nhttp://internal/", status=422)  # a playlist, not a video
    upload(officer, db, FAKE, recorded_at="2099-01-01T00:00:00Z", status=422)
    upload(officer, db, FAKE, recorded_at="2026-01-01T00:00:00", status=422)  # no time zone
    assert files() == []


def test_same_video_is_accepted_once(db, officer):
    job = upload(officer, db, FAKE, name="../../evil.mp4")
    assert job["status"] == "QUEUED"
    assert [f.parent for f in files()] == [get_settings().upload_dir]
    upload(officer, db, FAKE, status=409)
    assert len(files()) == 1
    files()[0].unlink()


class BrokenEngine:
    def __init__(self, error):
        self.error = error

    def process(self, *_):
        raise self.error


@pytest.mark.parametrize(
    ("error", "shown"),
    [(VideoError("Too long."), "Too long."), (RuntimeError("secret path"), "could not be")],
)
def test_failed_jobs_explain_themselves_safely(db, officer, error, shown):
    job = upload(officer, db, FAKE)
    worker.run_once(BrokenEngine(error))
    result = officer.get(f"/ai/jobs/{job['id']}")
    assert result["status"] == "FAILED"
    assert shown in result["error"]
    assert "secret" not in result["error"]
    assert files() == []


def test_jobs_of_a_dead_worker_are_picked_up_again(db, officer):
    upload(officer, db, FAKE)
    assert processing.claim_next(db).attempts == 1
    assert processing.claim_next(db) is None  # someone is working on it
    old = utcnow() - timedelta(hours=1)
    db.execute(update(ProcessingJob).values(heartbeat_at=old))
    db.commit()
    assert processing.claim_next(db).attempts == 2
    files()[0].unlink()


def test_video_to_fine(db, tmp_path, officer, owner):
    video = tmp_path / "demo.mp4"
    write_video(video)
    recorded = utcnow().replace(microsecond=0) - timedelta(hours=1)
    job = upload(officer, db, video.read_bytes(), recorded_at=recorded.isoformat())

    engine = worker.build_engine(get_settings())
    assert worker.run_once(engine)
    done = officer.get(f"/ai/jobs/{job['id']}")
    assert (done["status"], done["progress"], done["error"]) == ("COMPLETED", 100, None)
    assert files() == []  # the full video is not kept

    found = {
        v["violation_type"]["code"]: v
        for v in officer.get("/violations", params={"job_id": job["id"]})["items"]
    }
    assert {k: v["identification_status"] for k, v in found.items()} == {
        "OVER_SPEEDING": "REGISTERED",
        "WRONG_WAY": "REGISTERED",
        "RED_LIGHT": "UNREGISTERED",
        "ILLEGAL_PARKING": "UNKNOWN",
    }
    speeding = found["OVER_SPEEDING"]["id"]
    detail = officer.get(f"/violations/{speeding}")
    media = {e["kind"]: officer.get(f"/evidence/{e['id']}/file") for e in detail["evidence"]}
    assert set(media) == {"FRAME", "ANNOTATED", "VEHICLE", "PLATE", "CLIP"}
    assert media["FRAME"].startswith(b"\xff\xd8")
    assert media["CLIP"].startswith(b"\x1aE\xdf\xa3")

    officer.post(f"/violations/{speeding}/review", {"decision": "APPROVE"})
    assert owner.get("/fines")["items"][0]["violation"]["id"] == speeding
