import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import validate_email

from app.config import settings

SESSION_COOKIE = "rr_session"
CSRF_COOKIE = "rr_csrf"
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}", flags=re.ASCII)
HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)
DUMMY_HASH = HASHER.hash(secrets.token_urlsafe(32))


def normalize_email(value: str) -> tuple[str, str]:
    _, email = validate_email(value.strip())
    canonical = email.casefold()
    if len(email) > 254 or len(canonical) > 254:
        raise ValueError("Email quá dài")
    return email, canonical


def hash_password(password: str) -> str:
    return HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return HASHER.verify(password_hash, password)
    except (InvalidHashError, VerificationError):
        return False


def random_token() -> str:
    return secrets.token_urlsafe(32)


def valid_token(token: str | None) -> bool:
    return bool(token and TOKEN_PATTERN.fullmatch(token))


def digest(scope: str, value: str) -> bytes:
    key = settings().session_hmac_key.get_secret_value().encode()
    return hmac.digest(key, f"{scope}\0{value}".encode(), hashlib.sha256)


def session_active(
    now: datetime,
    last_seen_at: datetime,
    expires_at: datetime,
    revoked_at: datetime | None,
    idle_seconds: int,
) -> bool:
    return (
        revoked_at is None
        and now < expires_at
        and now - last_seen_at < timedelta(seconds=idle_seconds)
    )
