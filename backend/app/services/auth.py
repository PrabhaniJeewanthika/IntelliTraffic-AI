import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.core.database import utcnow
from app.core.errors import Unauthorized
from app.models import RefreshToken, User
from app.services import audit

_BAD_LOGIN = "Email or password is incorrect."


def authenticate(db: Session, email: str, password: str) -> User:
    settings = get_settings()
    user = db.scalar(select(User).where(User.email == email.lower()))
    valid = security.verify_password(password, user.password_hash if user else None)
    if user is None:
        raise Unauthorized(_BAD_LOGIN)

    now = utcnow()
    if user.locked_until and user.locked_until > now:
        # Same message as a wrong password: do not reveal that the account exists.
        raise Unauthorized(_BAD_LOGIN)
    if not valid:
        db.execute(
            update(User).where(User.id == user.id).values(failed_logins=User.failed_logins + 1)
        )
        db.refresh(user)
        if user.failed_logins >= settings.max_failed_logins:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            user.failed_logins = 0
            audit.record(db, None, "auth.locked", "user", user.id)
        db.commit()
        raise Unauthorized(_BAD_LOGIN)
    if not user.is_active:
        raise Unauthorized(_BAD_LOGIN)

    user.failed_logins = 0
    user.locked_until = None
    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(password)
    audit.record(db, user.id, "auth.login", "user", user.id)
    return user


def start_session(db: Session, user_id: int, family_id: str | None = None) -> str:
    token = security.new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id or secrets.token_hex(16),
            token_hash=security.hash_token(token),
            expires_at=utcnow() + timedelta(days=get_settings().refresh_token_days),
        )
    )
    return token


def rotate_session(db: Session, token: str) -> tuple[User, str]:
    """Swap a refresh token for a new one. Reusing an old token ends the session."""
    row = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == security.hash_token(token))
    )
    if row is None or row.expires_at <= utcnow():
        raise Unauthorized("Your session has ended. Sign in again.")
    claimed = db.execute(
        update(RefreshToken)
        .where(RefreshToken.id == row.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    ).rowcount
    if not claimed:
        _revoke_family(db, row.family_id)
        audit.record(db, row.user_id, "auth.refresh_reuse", "user", row.user_id)
        db.commit()
        raise Unauthorized("Your session has ended. Sign in again.")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        db.commit()
        raise Unauthorized("Your session has ended. Sign in again.")
    return user, start_session(db, user.id, row.family_id)


def end_session(db: Session, token: str) -> None:
    family = db.scalar(
        select(RefreshToken.family_id).where(RefreshToken.token_hash == security.hash_token(token))
    )
    if family:
        _revoke_family(db, family)


def end_all_sessions(db: Session, user_id: int) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def _revoke_family(db: Session, family_id: str) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
