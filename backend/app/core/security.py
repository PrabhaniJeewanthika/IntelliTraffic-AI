"""Password hashing, access tokens and signatures."""

import hashlib
import hmac
import secrets
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings
from app.core.database import utcnow

_hasher = PasswordHasher()  # Argon2id with the library's recommended cost
_ISSUER = "intellitraffic"
# Verified when the account does not exist, so both cases take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def create_access_token(user_id: int) -> tuple[str, int]:
    settings = get_settings()
    lifetime = timedelta(minutes=settings.access_token_minutes)
    now = utcnow()
    token = jwt.encode(
        {"sub": str(user_id), "iss": _ISSUER, "iat": now, "exp": now + lifetime, "typ": "access"},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    return token, int(lifetime.total_seconds())


def read_access_token(token: str) -> int | None:
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            issuer=_ISSUER,
            options={"require": ["exp", "iat", "sub", "iss"]},
        )
        return int(claims["sub"]) if claims.get("typ") == "access" else None
    except (jwt.PyJWTError, ValueError):
        return None


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    """Refresh tokens are high entropy, so a fast hash is enough."""
    return hashlib.sha256(token.encode()).hexdigest()


def sign_webhook(timestamp: str, body: bytes) -> str:
    secret = get_settings().payment_webhook_secret.get_secret_value().encode()
    return hmac.new(secret, timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def verify_webhook(timestamp: str, body: bytes, signature: str, max_age: int = 300) -> bool:
    try:
        age = abs(utcnow().timestamp() - int(timestamp))
    except ValueError:
        return False
    expected = sign_webhook(timestamp, body)
    return age <= max_age and hmac.compare_digest(expected.encode(), signature.encode())
