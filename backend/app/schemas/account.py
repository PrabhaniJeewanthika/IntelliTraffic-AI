from datetime import datetime
from typing import Annotated

from pydantic import EmailStr, Field, StringConstraints, field_validator

from app.models.enums import RoleName
from app.schemas.common import In, Out

Password = Annotated[str, Field(min_length=12, max_length=128)]
Name = Annotated[str, StringConstraints(min_length=2, max_length=120)]
Phone = Annotated[str, StringConstraints(pattern=r"^\+?\d{9,15}$")]


class LoginIn(In):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]


class RegisterIn(In):
    email: EmailStr
    full_name: Name
    phone: Phone | None = None
    password: Password

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


class StaffIn(RegisterIn):
    role: RoleName


class UserPatch(In):
    is_active: bool


class PasswordChange(In):
    current_password: Annotated[str, Field(max_length=128)]
    new_password: Password


class UserOut(Out):
    id: int
    email: str
    full_name: str
    phone: str | None
    role: RoleName = Field(validation_alias="role_name")
    is_active: bool
    created_at: datetime


class TokenOut(Out):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - a scheme name, not a secret
    expires_in: int
    user: UserOut


class AuditOut(Out):
    sequence: int
    actor_id: int | None
    action: str
    entity: str
    entity_id: int | None
    details: str
    created_at: datetime


class AuditCheck(Out):
    intact: bool
    entries_checked: int
    first_broken: int | None


class Message(Out):
    message: str
