import os
from uuid import uuid4

from sqlalchemy import delete

from app.auth.service import register
from app.cli import provision_admin
from app.config import settings
from app.db import sessions
from app.models import RateLimitBucket
from app.schemas import Registration
from app.security import digest

configuration = settings()
assert configuration.allow_test_db and configuration.db_name == "retrorank_m1_test"
with sessions().begin() as db:
    for scope in ("register_ip", "login_ip"):
        db.execute(
            delete(RateLimitBucket).where(
                RateLimitBucket.scope == scope,
                RateLimitBucket.subject_hash == digest(scope, "127.0.0.1"),
            )
        )
provision_admin(
    Registration(
        email=os.environ["RR_E2E_ADMIN_EMAIL"],
        password=os.environ["RR_E2E_ADMIN_PASSWORD"],
        display_name="Quản trị kiểm thử",
    )
)
if user_email := os.environ.get("RR_E2E_USER_EMAIL"):
    register(
        Registration(
            email=user_email,
            password=os.environ["RR_E2E_USER_PASSWORD"],
            display_name="Nghiên cứu viên phân tích",
        ),
        f"2001:db8::{uuid4().hex[:4]}:{uuid4().hex[:4]}",
        uuid4().hex,
    )
