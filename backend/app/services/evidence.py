"""Encrypted evidence files on disk, checked against their hash on every read."""

import hashlib
import os
import secrets
from datetime import timedelta
from pathlib import Path

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.config import get_settings
from app.core.database import utcnow
from app.core.errors import AppError, NotFound
from app.models import Evidence, Fine
from app.models.enums import EvidenceKind, FineStatus
from app.services import audit

# Full frames and clips can show other people, so owners do not get them.
OWNER_KINDS = frozenset({EvidenceKind.ANNOTATED, EvidenceKind.VEHICLE, EvidenceKind.PLATE})


class EvidenceDamaged(AppError):
    status = 500
    code = "evidence_damaged"


def _path(storage_name: str) -> Path:
    return get_settings().evidence_dir / storage_name[:2] / storage_name


def store(kind: EvidenceKind, media_type: str, data: bytes, seconds: float) -> Evidence:
    name = secrets.token_hex(24)
    path = _path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as file:
        file.write(crypto.encrypt(data, name))
        file.flush()
        os.fsync(file.fileno())
    return Evidence(
        kind=kind,
        media_type=media_type,
        storage_name=name,
        file_hash=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        frame_seconds=seconds,
    )


def load(item: Evidence) -> bytes:
    if item.purged_at:
        raise NotFound("This evidence was deleted under the retention policy.")
    try:
        data = crypto.decrypt(_path(item.storage_name).read_bytes(), item.storage_name)
    except (OSError, crypto.DecryptionFailed) as exc:
        raise EvidenceDamaged("This evidence file is missing or was changed.") from exc
    if hashlib.sha256(data).hexdigest() != item.file_hash:
        raise EvidenceDamaged("This evidence file does not match its recorded hash.")
    return data


def discard(items: list[Evidence]) -> None:
    for item in items:
        _path(item.storage_name).unlink(missing_ok=True)


def purge_expired(db: Session, batch: int = 200) -> int:
    """Delete old files, except where a fine is still open. Hashes are kept."""
    cutoff = utcnow() - timedelta(days=get_settings().evidence_retention_days)
    open_fine = exists().where(
        Fine.violation_id == Evidence.violation_id,
        Fine.status.in_([FineStatus.ISSUED, FineStatus.DISPUTED]),
    )
    items = list(
        db.scalars(
            select(Evidence)
            .where(Evidence.created_at < cutoff, Evidence.purged_at.is_(None), ~open_fine)
            .limit(batch)
        )
    )
    if not items:
        return 0
    for item in items:
        item.purged_at = utcnow()
    audit.record(db, None, "evidence.purged", "evidence", None, ids=[i.id for i in items][:200])
    db.commit()
    discard(items)
    return len(items)
