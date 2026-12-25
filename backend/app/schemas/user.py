from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import EmailStr, Field, ValidationInfo, field_validator, model_validator

from app.core.security import PasswordPolicyError, validate_password_strength
from app.models.enums import Department, UserRole
from app.schemas.common import ORMModel


def _validate_password(value: str) -> str:
    try:
        validate_password_strength(value)
    except PasswordPolicyError as exc:
        raise ValueError("; ".join(exc.errors)) from exc
    return value


def _validate_department_other(department: Department | None, other: str | None) -> str | None:
    """Normalise the free-text department label and require it for OTHER."""
    cleaned = other.strip() if other else None
    if department == Department.OTHER and not cleaned:
        raise ValueError("A description is required when department is 'other'")
    if department is not None and department != Department.OTHER:
        return None
    return cleaned


class LoginRequest(ORMModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserSummary(ORMModel):
    id: UUID
    name: str
    email: EmailStr
    role: UserRole
    department: Department | None = None
    department_other: str | None = None
    is_active: bool


class UserRead(UserSummary):
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AuthResponse(ORMModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserRead


class ChangePasswordRequest(ORMModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    _validate_new_password = field_validator("new_password")(_validate_password)

    @model_validator(mode="after")
    def password_must_change(self) -> "ChangePasswordRequest":
        if self.current_password == self.new_password:
            raise ValueError("New password must be different from the current password")
        return self


DEFAULT_TEMPORARY_PASSWORD = "JatayuTEST1#"


class UserCreate(ORMModel):
    name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    role: UserRole = UserRole.USER
    department: Department
    department_other: str | None = Field(default=None, max_length=100, validate_default=True)
    temporary_password: str = Field(
        default=DEFAULT_TEMPORARY_PASSWORD, min_length=8, max_length=128
    )

    _validate_temporary_password = field_validator("temporary_password")(_validate_password)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("department_other")
    @classmethod
    def validate_department_other(cls, value: str | None, info: ValidationInfo) -> str | None:
        return _validate_department_other(info.data.get("department"), value)


class UserUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    role: UserRole | None = None
    department: Department | None = None
    department_other: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        return value.strip() if value else value

    @model_validator(mode="after")
    def department_required_when_set(self) -> "UserUpdate":
        if "department" in self.model_fields_set and self.department is None:
            raise ValueError("Department is required")
        return self


class PasswordResetRequest(ORMModel):
    new_password: str = Field(min_length=8, max_length=128)

    _validate_new_password = field_validator("new_password")(_validate_password)


class ForgotPasswordRequest(ORMModel):
    email: EmailStr


class ResetPasswordWithTokenRequest(ORMModel):
    token: str = Field(min_length=40, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)

    _validate_new_password = field_validator("new_password")(_validate_password)
