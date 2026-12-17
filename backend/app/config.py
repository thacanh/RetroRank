from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    db_host: str = "mysql"
    db_port: int = Field(default=3306, ge=1, le=65535)
    db_name: str = "retrorank"
    db_user: str = "rr_app"
    db_password: SecretStr
    session_hmac_key: SecretStr
    app_origin: str = "http://localhost:5173"
    cookie_secure: bool = False
    trust_proxy: bool = False
    signup_enabled: bool = True
    allow_test_db: bool = False
    checkpoint_root: Path = Path("/checkpoints")
    research_archive_root: Path = Path("/research-archives")
    live_model_url: str = "http://live-model:8090"
    generator_lease_seconds: int = Field(default=45, ge=1, le=600)
    generator_wait_seconds: float = Field(default=30.0, ge=0.5, le=300)
    session_idle_seconds: int = Field(default=7200, ge=1)
    session_absolute_seconds: int = Field(default=86400, ge=1, le=86400)

    @model_validator(mode="after")
    def validate_deployment(self) -> "Settings":
        if len(self.session_hmac_key.get_secret_value().encode()) < 32:
            raise ValueError("SESSION_HMAC_KEY must contain at least 32 bytes")
        if not self.db_password.get_secret_value() or self.db_user.casefold() == "root":
            raise ValueError("A non-root database account with credentials is required")
        origin = urlsplit(self.app_origin)
        if (
            origin.scheme not in {"http", "https"}
            or not origin.hostname
            or origin.username is not None
            or self.app_origin != f"{origin.scheme}://{origin.netloc}"
        ):
            raise ValueError("APP_ORIGIN must be an HTTP(S) origin")
        if origin.scheme == "https" and not self.cookie_secure:
            raise ValueError("HTTPS requires COOKIE_SECURE")
        if origin.scheme == "http" and origin.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("HTTP is restricted to loopback origins")
        if self.session_idle_seconds > self.session_absolute_seconds:
            raise ValueError("Idle expiry must not exceed absolute expiry")
        return self


@lru_cache
def settings() -> Settings:
    return Settings()
