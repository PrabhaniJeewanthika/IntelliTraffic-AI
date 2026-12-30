"""Tamper-evident audit trail.

Every entry stores a hash over its own content and the previous entry's hash.
Editing or deleting a row in the database breaks the chain from that point on.
"""

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models import AuditHead, AuditLog

GENESIS = "0" * 64


def _digest(entry: AuditLog) -> str:
    created: datetime = entry.created_at
    content = json.dumps(
        [
            entry.sequence,
            entry.actor_id,
            entry.action,
            entry.entity,
            entry.entity_id,
            entry.details,
            int(created.timestamp()),
            entry.previous_hash,
        ],
        separators=(",", ":"),
    )
    return hashlib.sha256(content.encode()).hexdigest()


def record(
    db: Session,
    actor_id: int | None,
    action: str,
    entity: str,
    entity_id: int | None = None,
    **details: Any,
) -> None:
    """Add an entry to the current transaction. The caller commits."""
    # Updating first takes the row lock, so concurrent writers queue up here.
    db.execute(update(AuditHead).where(AuditHead.id == 1).values(sequence=AuditHead.sequence + 1))
    sequence, last_hash = db.execute(select(AuditHead.sequence, AuditHead.last_hash)).one()
    entry = AuditLog(
        sequence=sequence,
        actor_id=actor_id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        details=json.dumps(details, default=str, sort_keys=True)[:2000],
        created_at=utcnow().replace(microsecond=0),
        previous_hash=last_hash,
    )
    entry.entry_hash = _digest(entry)
    db.add(entry)
    db.execute(update(AuditHead).where(AuditHead.id == 1).values(last_hash=entry.entry_hash))


def verify_chain(db: Session) -> tuple[bool, int, int | None]:
    """Return (is intact, entries checked, first broken sequence)."""
    previous, expected = GENESIS, 1
    rows = db.scalars(
        select(AuditLog).order_by(AuditLog.sequence).execution_options(yield_per=1000)
    )
    for entry in rows:
        if (
            entry.sequence != expected
            or entry.previous_hash != previous
            or entry.entry_hash != _digest(entry)
        ):
            return False, expected - 1, expected
        previous, expected = entry.entry_hash, expected + 1
    head = db.execute(select(AuditHead.sequence, AuditHead.last_hash)).one()
    if head.sequence != expected - 1 or head.last_hash != previous:
        return False, expected - 1, expected
    return True, expected - 1, None
