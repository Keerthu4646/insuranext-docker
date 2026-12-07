import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Role = Literal["customer", "underwriter", "admin"]


def _check_password(v: str) -> str:
    # BR-AUTH-2
    if not (re.search(r"[A-Z]", v) and re.search(r"[a-z]", v) and re.search(r"\d", v)):
        raise ValueError("password must contain upper, lower case letters and a digit")
    if len(v.encode()) > 72:
        raise ValueError("password too long")
    return v


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=10, max_length=72)

    _pw = field_validator("password")(_check_password)


class CreateStaffRequest(RegisterRequest):
    roles: list[Role] = Field(min_length=1)


class UpdateUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool | None = None
    roles: list[Role] | None = Field(default=None, min_length=1)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str = Field(min_length=20, max_length=200)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int
    roles: list[Role]


class UserOut(BaseModel):
    """Output guardian: password hash and lockout counters are never serialized."""

    model_config = ConfigDict(from_attributes=True)
    id: str
    email: EmailStr
    roles: list[Role]
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None
