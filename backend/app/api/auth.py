from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, Db
from app.core import security
from app.core.config import get_settings
from app.core.errors import Conflict, Unauthorized
from app.core.ratelimit import login_limiter, register_limiter
from app.models import Role, User
from app.models.enums import RoleName
from app.schemas.account import LoginIn, Message, PasswordChange, RegisterIn, TokenOut, UserOut
from app.services import audit, auth

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "refresh_token"
RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE)]


def _set_cookie(response: Response, token: str) -> None:
    """The refresh token stays out of JavaScript's reach."""
    settings = get_settings()
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.refresh_token_days * 86400,
        path="/api/auth",
        httponly=True,
        secure=settings.is_production,
        samesite="strict",
    )


def _token_response(user: User) -> TokenOut:
    token, seconds = security.create_access_token(user.id)
    return TokenOut(access_token=token, expires_in=seconds, user=UserOut.model_validate(user))


@router.post("/register", status_code=201, dependencies=[Depends(register_limiter)])
def register(body: RegisterIn, db: Db) -> Message:
    """Create a vehicle owner account. Staff accounts are made by an administrator."""
    role = db.scalars(select(Role).where(Role.name == RoleName.OWNER)).one()
    user = User(
        email=body.email,
        full_name=body.full_name,
        phone=body.phone,
        password_hash=security.hash_password(body.password),
        role_id=role.id,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("An account with this email already exists.") from exc
    audit.record(db, user.id, "user.registered", "user", user.id)
    db.commit()
    return Message(message="Account created. You can sign in now.")


@router.post("/login", dependencies=[Depends(login_limiter)])
def login(body: LoginIn, response: Response, db: Db) -> TokenOut:
    user = auth.authenticate(db, body.email, body.password)
    token = auth.start_session(db, user.id)
    db.commit()
    _set_cookie(response, token)
    return _token_response(user)


@router.post("/refresh")
def refresh(response: Response, db: Db, refresh_token: RefreshCookie = None) -> TokenOut:
    if not refresh_token:
        raise Unauthorized("Sign in to continue.")
    user, token = auth.rotate_session(db, refresh_token)
    db.commit()
    _set_cookie(response, token)
    return _token_response(user)


@router.post("/logout", status_code=204)
def logout(response: Response, db: Db, refresh_token: RefreshCookie = None) -> None:
    if refresh_token:
        auth.end_session(db, refresh_token)
        db.commit()
    response.delete_cookie(COOKIE, path="/api/auth")


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/password", dependencies=[Depends(login_limiter)])
def change_password(body: PasswordChange, user: CurrentUser, db: Db) -> Message:
    if not security.verify_password(body.current_password, user.password_hash):
        raise Conflict("Your current password is incorrect.")
    user.password_hash = security.hash_password(body.new_password)
    auth.end_all_sessions(db, user.id)
    audit.record(db, user.id, "user.password_changed", "user", user.id)
    db.commit()
    return Message(message="Password changed. Sign in again on your devices.")
