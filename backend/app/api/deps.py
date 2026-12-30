from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import Forbidden, Unauthorized
from app.core.security import read_access_token
from app.models import User
from app.models.enums import RoleName

Db = Annotated[Session, Depends(get_db)]
_bearer = HTTPBearer(auto_error=False)


def current_user(
    db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> User:
    user_id = read_access_token(credentials.credentials) if credentials else None
    # Loaded on every request so a disabled account loses access immediately.
    user = db.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        raise Unauthorized("Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require(*roles: RoleName):
    def check(user: CurrentUser) -> User:
        if user.role_name not in roles:
            raise Forbidden("Your account does not have access to this.")
        return user

    return check


Admin = Annotated[User, Depends(require(RoleName.ADMIN))]
Officer = Annotated[User, Depends(require(RoleName.OFFICER))]
Staff = Annotated[User, Depends(require(RoleName.ADMIN, RoleName.OFFICER))]
Owner = Annotated[User, Depends(require(RoleName.OWNER))]
