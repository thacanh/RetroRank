from datetime import UTC, datetime
from json import dumps
from typing import Literal
from unicodedata import category

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.models import AccountStatus, ActorKind, Outcome, Role
from app.security import normalize_email


def clean_display_name(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 100 or any(category(char) == "Cc" for char in value):
        raise ValueError("Tên hiển thị phải có từ 1 đến 100 ký tự hợp lệ")
    return value


def validate_new_password(value: SecretStr) -> SecretStr:
    raw = value.get_secret_value()
    if not 12 <= len(raw) <= 128 or any(category(char) == "Cc" for char in raw):
        raise ValueError("Mật khẩu phải có từ 12 đến 128 ký tự hợp lệ")
    return value


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Credentials(Input):
    email: str = Field(min_length=1, max_length=254, json_schema_extra={"format": "email"})
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, email: str) -> str:
        return normalize_email(email)[0]


class Registration(Credentials):
    display_name: str = Field(min_length=1, max_length=100)

    _name = field_validator("display_name")(clean_display_name)
    _password = field_validator("password")(validate_new_password)


class ProfileUpdate(Input):
    display_name: str = Field(min_length=1, max_length=100)

    _name = field_validator("display_name")(clean_display_name)


class PasswordChange(Input):
    current_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: SecretStr = Field(min_length=12, max_length=128)

    _password = field_validator("new_password")(validate_new_password)


class Reason(Input):
    reason_code: Literal["ACCOUNT_REVIEW", "SECURITY", "USER_REQUEST"]


class StatusChange(Reason):
    status: Literal["ACTIVE", "DISABLED"]


class RegisteredUser(BaseModel):
    id: str
    display_name: str


class UserView(RegisteredUser):
    email: str
    role: Role
    status: AccountStatus


class LoginResult(BaseModel):
    user: UserView


class AdminUserView(UserView):
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def attach_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC)


class AuditView(BaseModel):
    id: str
    actor_user_id: str | None
    actor_kind: ActorKind
    event_type: str
    target_type: str | None
    target_id: str | None
    request_id: str | None
    outcome: Outcome
    metadata: dict[str, str] | None
    created_at: datetime

    @field_validator("metadata", mode="before")
    @classmethod
    def serialize_metadata(cls, value: dict[str, object] | None) -> dict[str, str] | None:
        if value is None:
            return None
        return {
            key: item if isinstance(item, str) else dumps(item, ensure_ascii=False)
            for key, item in value.items()
        }

    @field_validator("created_at")
    @classmethod
    def attach_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC)


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None
    has_more: bool


class HealthView(BaseModel):
    status: Literal["live", "ready"]


class SystemView(BaseModel):
    status: Literal["ready", "unavailable"]
    database: Literal["ready", "unavailable"]
    database_version: str | None
    schema_revision: str | None
