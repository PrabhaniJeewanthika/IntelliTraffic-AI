"""Video upload. Processing itself happens in the worker, not in the API."""

import hashlib
import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import AwareDatetime, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.api.deps import Db, Staff
from app.core.config import get_settings
from app.core.database import utcnow
from app.core.errors import Conflict, NotFound, PayloadTooLarge, TooManyRequests, Unprocessable
from app.core.ratelimit import upload_limiter
from app.models import Camera, ProcessingJob, User
from app.models.enums import JobStatus
from app.schemas.common import Limit, Offset, Page
from app.schemas.traffic import JobOut
from app.services import audit

router = APIRouter(prefix="/ai", tags=["AI monitoring"])
_CHUNK = 1024 * 1024

_FORM = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["camera_id", "video"],
                    "properties": {
                        "camera_id": {"type": "integer"},
                        "recorded_at": {"type": "string", "format": "date-time"},
                        "video": {"type": "string", "format": "binary"},
                    },
                }
            }
        },
    }
}


def _extension(head: bytes) -> str:
    """Trust the file's own signature, never its name or declared type."""
    if head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "avi"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "webm"
    raise Unprocessable("Upload an MP4, AVI, MKV or WebM video.")


def _save(upload: UploadFile) -> tuple[str, str]:
    settings = get_settings()
    source = upload.file
    extension = _extension(source.read(12))
    source.seek(0)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(24)}.{extension}"
    path = settings.upload_dir / name
    digest, size = hashlib.sha256(), 0
    try:
        with open(path, "xb") as target:
            while chunk := source.read(_CHUNK):
                size += len(chunk)
                if size > settings.max_upload_mb * _CHUNK:
                    raise PayloadTooLarge(f"The video is larger than {settings.max_upload_mb} MB.")
                digest.update(chunk)
                target.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return name, digest.hexdigest()


def _create_job(
    db, user: User, camera_id: int, recorded_at: datetime | None, upload: UploadFile
) -> JobOut:
    camera = db.get(Camera, camera_id)
    if camera is None or not camera.is_active:
        raise NotFound("Camera not found or switched off.")
    active = db.scalar(
        select(func.count(ProcessingJob.id)).where(
            ProcessingJob.status.in_([JobStatus.QUEUED, JobStatus.PROCESSING])
        )
    )
    if (active or 0) >= get_settings().max_active_jobs:
        raise TooManyRequests("Too many videos are waiting. Try again when some have finished.")
    name, digest = _save(upload)
    try:
        # The same footage twice would mean two fines for one offence.
        duplicate = db.scalar(
            select(ProcessingJob.id).where(
                ProcessingJob.camera_id == camera.id,
                ProcessingJob.file_hash == digest,
                ProcessingJob.status != JobStatus.FAILED,
            )
        )
        if duplicate:
            raise Conflict(f"This video was already uploaded for this camera (job {duplicate}).")
        job = ProcessingJob(
            camera=camera,
            uploaded_by=user.id,
            file_name=name,
            file_hash=digest,
            recorded_at=recorded_at or utcnow(),
        )
        db.add(job)
        db.flush()
        audit.record(db, user.id, "video.uploaded", "processing_job", job.id, sha256=digest)
        db.commit()
    except BaseException:
        (get_settings().upload_dir / name).unlink(missing_ok=True)
        raise
    return JobOut.model_validate(job)


@router.post(
    "/process-video",
    status_code=202,
    dependencies=[Depends(upload_limiter)],
    openapi_extra=_FORM,
)
async def process_video(request: Request, user: Staff, db: Db) -> JobOut:
    # The form is read here, after the access check, so that strangers
    # cannot make the server store large uploads.
    async with request.form(max_files=1, max_fields=5) as form:
        upload = form.get("video")
        if not isinstance(upload, UploadFile):
            raise Unprocessable("Choose a video to upload.")
        try:
            camera_id = TypeAdapter(int).validate_python(form.get("camera_id"))
            recorded = form.get("recorded_at") or None
            recorded_at = TypeAdapter(AwareDatetime | None).validate_python(recorded)
        except ValidationError as exc:
            raise Unprocessable(
                "Choose a camera and a valid recording time with its time zone."
            ) from exc
        if recorded_at and recorded_at > utcnow():
            raise Unprocessable("The recording time cannot be in the future.")
        return await run_in_threadpool(_create_job, db, user, camera_id, recorded_at, upload)


@router.get("/jobs")
def list_jobs(_: Staff, db: Db, limit: Limit = 20, offset: Offset = 0) -> Page[JobOut]:
    total = db.scalar(select(func.count(ProcessingJob.id))) or 0
    rows = db.scalars(
        select(ProcessingJob)
        .options(joinedload(ProcessingJob.camera))
        .order_by(ProcessingJob.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return Page(items=[JobOut.model_validate(j) for j in rows], total=total)


@router.get("/jobs/{job_id}")
def get_job(job_id: int, _: Staff, db: Db) -> JobOut:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise NotFound("Job not found.")
    return JobOut.model_validate(job)
