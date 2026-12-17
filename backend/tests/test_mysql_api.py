from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text, update
from sqlalchemy.exc import IntegrityError

from app import structures
from app.auth.service import authenticate
from app.cli import provision_admin
from app.config import settings
from app.db import SCHEMA_REVISION, database_status, engine, sessions, utc_now
from app.errors import ApiError
from app.main import app
from app.models import AccountStatus, AuditEvent, AuthSession, RateLimitBucket, User
from app.schemas import ProfileUpdate, Registration
from app.security import digest
from app.users.service import update_profile

pytestmark = pytest.mark.integration
PASSWORD = "Passphrase for m1 test "
NEW_PASSWORD = "Replacement m1 passphrase 44"
ORIGIN = "http://localhost:8080"


def make_client() -> TestClient:
    ip = f"2001:db8::{uuid4().hex[:4]}:{uuid4().hex[:4]}"
    return TestClient(app, headers={"Origin": ORIGIN, "X-Real-IP": ip}, base_url=ORIGIN)


@pytest.fixture(autouse=True)
def isolated_database():
    config = settings()
    assert config.allow_test_db and config.db_name == "retrorank_m1_test"
    version, revision = database_status()
    assert version.startswith("8.4.") and revision == SCHEMA_REVISION


def email() -> str:
    return "m1-" + uuid4().hex + "@example.com"


def register(client: TestClient, address: str | None = None):
    address = address or email()
    result = client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "display_name": "Người kiểm thử",
            "password": PASSWORD,
        },
    )
    assert result.status_code == 201, result.text
    return address, result.json()["id"]


def login(client: TestClient, address: str, password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": address, "password": password})


def csrf(client: TestClient):
    return {"X-CSRF-Token": client.cookies["rr_csrf"]}


def admin_client():
    address = email()
    provision_admin(
        Registration(email=address, display_name="Quản trị kiểm thử", password=PASSWORD)
    )
    client = make_client()
    assert login(client, address).status_code == 200
    return client


def test_schema_foreign_keys_indexes_and_version():
    schema = inspect(engine())
    names = set(schema.get_table_names())
    assert {
        "alembic_version",
        "users",
        "auth_sessions",
        "rate_limit_buckets",
        "audit_events",
    } <= names
    assert {fk["name"] for fk in schema.get_foreign_keys("auth_sessions")} == {"fk_sessions_user"}
    assert {fk["name"] for fk in schema.get_foreign_keys("audit_events")} == {"fk_audit_actor"}
    assert {"ix_sessions_user", "ix_sessions_expiry"} <= {
        index["name"] for index in schema.get_indexes("auth_sessions")
    }
    with engine().connect() as db:
        rows = db.execute(
            text(
                "SELECT ENGINE, TABLE_COLLATION FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
            )
        )
        assert all(name == "InnoDB" and coll.startswith("utf8mb4_") for name, coll in rows)
    with pytest.raises(IntegrityError), sessions().begin() as db:
        now = utc_now()
        db.add(
            AuthSession(
                user_id=2**63,
                token_hash=b"z" * 32,
                csrf_hash=b"a" * 32,
                created_at=now,
                last_seen_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )


def test_registration_persistence_duplicate_and_rollback():
    with make_client() as client:
        address, user_id = register(client)
        dupe = client.post(
            "/api/v1/auth/register",
            json={
                "email": address.upper(),
                "display_name": "Duplicate",
                "password": PASSWORD,
            },
        )
        assert (
            dupe.status_code == 409 and dupe.json()["error"]["code"] == "REGISTRATION_UNAVAILABLE"
        )
        with sessions()() as db:
            entry = db.get(User, int(user_id))
            assert entry is not None and entry.password_hash.startswith("$argon2id$")
            assert db.scalar(
                select(AuditEvent.id).where(
                    AuditEvent.target_id == user_id, AuditEvent.event_type == "REGISTER"
                )
            )
        with pytest.raises(RuntimeError, match="rollback check"), sessions().begin() as db:
            entry = db.get(User, int(user_id))
            entry.status = AccountStatus.DISABLED
            db.flush()
            raise RuntimeError("rollback check")
        with sessions()() as db:
            assert db.get(User, int(user_id)).status == AccountStatus.ACTIVE


def test_concurrent_registration_uses_unique_index():
    address = email()
    barrier = Barrier(2)

    def request():
        with make_client() as client:
            barrier.wait(6)
            return client.post(
                "/api/v1/auth/register",
                json={"email": address, "display_name": "Race", "password": PASSWORD},
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: request(), range(2))) == [201, 409]
    with sessions()() as db:
        assert len(list(db.scalars(select(User.id).where(User.email_normalized == address)))) == 1


def test_login_logout_rotation_cookie_hash_session_restore():
    with make_client() as client, make_client() as other:
        address, user_id = register(client)
        failed = login(client, address, "wrong password")
        assert failed.status_code == 401
        assert failed.json()["error"]["code"] == login(other, email()).json()["error"]["code"]
        reply = login(client, address)
        assert reply.status_code == 200
        assert reply.json()["user"]["role"] == "USER"
        assert "password" not in reply.text and "token" not in reply.text
        cookies = reply.headers.get_list("set-cookie")
        session_header = next(value for value in cookies if value.startswith("rr_session"))
        assert all(
            attr in session_header.lower()
            for attr in ("httponly", "samesite=lax", "path=/", "max-age=")
        )
        old_token = client.cookies["rr_session"]
        other.cookies.set("rr_session", old_token)
        assert other.get("/api/v1/auth/me").json()["id"] == user_id
        with sessions()() as db:
            row = db.scalar(
                select(AuthSession).where(AuthSession.token_hash == digest("session", old_token))
            )
            assert row is not None and row.token_hash != old_token.encode()
        assert login(client, address).status_code == 200
        assert client.cookies["rr_session"] != old_token
        assert other.get("/api/v1/auth/me").status_code == 401
        other.cookies.set("rr_session", client.cookies["rr_session"])
        assert client.post("/api/v1/auth/logout", headers=csrf(client)).status_code == 204
        assert other.get("/api/v1/auth/me").status_code == 401
        assert client.post("/api/v1/auth/logout").status_code == 204


@pytest.mark.parametrize("idle", [False, True])
def test_absolute_and_idle_expiry(idle):
    with make_client() as client:
        address, _ = register(client)
        assert login(client, address).status_code == 200
        token = client.cookies["rr_session"]
        expired = utc_now() - timedelta(days=1)
        with sessions().begin() as db:
            db.execute(
                update(AuthSession)
                .where(AuthSession.token_hash == digest("session", token))
                .values(**({"last_seen_at": expired} if idle else {"expires_at": expired}))
            )
        response = client.get("/api/v1/auth/me")
        assert response.status_code == 401 and response.json()["error"]["code"] == "SESSION_EXPIRED"


def test_guest_admin_cross_user_input_csrf_origin_and_errors():
    with make_client() as client, make_client() as foreign:
        assert client.get("/api/v1/auth/me").status_code == 401
        payload = {"email": email(), "display_name": "Role Injection", "password": PASSWORD}
        bad_origin = client.post(
            "/api/v1/auth/register", json=payload, headers={"Origin": "https://wrong.invalid"}
        )
        assert bad_origin.status_code == 403
        invalid = client.post("/api/v1/auth/register", json={**payload, "role": "ADMIN"})
        assert invalid.status_code == 422
        assert (
            PASSWORD not in invalid.text
            and invalid.headers["X-Request-ID"] == invalid.json()["request_id"]
        )
        address, user_id = register(client)
        other_address, other_id = register(foreign)
        assert (
            login(client, address).status_code == login(foreign, other_address).status_code == 200
        )
        assert client.get(f"/api/v1/admin/users/{other_id}").status_code == 403
        assert (
            client.patch(
                f"/api/v1/users/{other_id}", json={"display_name": "Denied"}, headers=csrf(client)
            ).status_code
            == 404
        )
        assert (
            client.patch("/api/v1/users/me", json={"display_name": "Missing CSRF"}).status_code
            == 403
        )
        headers = {**csrf(client), "Origin": "https://wrong.invalid"}
        assert (
            client.patch(
                "/api/v1/users/me", json={"display_name": "Wrong origin"}, headers=headers
            ).status_code
            == 403
        )
        assert (
            client.patch(
                "/api/v1/users/me",
                json={"display_name": "Denied", "id": other_id},
                headers=csrf(client),
            ).status_code
            == 422
        )
        edited = client.patch(
            "/api/v1/users/me", json={"display_name": "Owned account"}, headers=csrf(client)
        )
        assert edited.status_code == 200 and edited.json()["id"] == user_id
        assert foreign.get("/api/v1/auth/me").json()["display_name"] == "Người kiểm thử"


def test_password_change_and_logout_all_revoke_other_sessions():
    with make_client() as client, make_client() as other:
        address, _ = register(client)
        assert login(client, address).status_code == login(other, address).status_code == 200
        invalid = {"current_password": "wrong", "new_password": NEW_PASSWORD}
        assert (
            client.post(
                "/api/v1/users/me/change-password", json=invalid, headers=csrf(client)
            ).status_code
            == 401
        )
        invalid["current_password"] = PASSWORD
        assert (
            client.post(
                "/api/v1/users/me/change-password", json=invalid, headers=csrf(client)
            ).status_code
            == 204
        )
        assert other.get("/api/v1/auth/me").status_code == 401
        assert login(client, address).status_code == 401
        assert (
            login(client, address, NEW_PASSWORD).status_code
            == login(other, address, NEW_PASSWORD).status_code
            == 200
        )
        assert client.post("/api/v1/auth/logout-all", headers=csrf(client)).status_code == 204
        assert other.get("/api/v1/auth/me").status_code == 401


def test_rate_limit_failure_budget_and_duplicate_signup_budget():
    with make_client() as client:
        address, _ = register(client)
        for _ in range(5):
            assert login(client, address, "wrong").status_code == 401
        limited = login(client, address)
        assert limited.status_code == 429 and 0 < int(limited.headers["retry-after"]) <= 900
    with make_client() as client:
        for _ in range(5):
            register(client)
        assert (
            client.post(
                "/api/v1/auth/register",
                json={
                    "email": email(),
                    "display_name": "Limit",
                    "password": PASSWORD,
                },
            ).status_code
            == 429
        )


def test_login_retains_ip_budget_and_sets_secure_cookies_for_https(monkeypatch):
    config = settings()
    monkeypatch.setattr(config, "app_origin", "https://localhost:8080")
    monkeypatch.setattr(config, "cookie_secure", True)
    ip = f"2001:db8::{int(uuid4().hex[:4], 16):x}:{int(uuid4().hex[:4], 16):x}"
    with TestClient(
        app, base_url=config.app_origin, headers={"Origin": config.app_origin, "X-Real-IP": ip}
    ) as client:
        address, _ = register(client)
        response = login(client, address)
        assert response.status_code == 200
        assert all("secure" in line.lower() for line in response.headers.get_list("set-cookie"))
        assert client.get("/api/v1/auth/me").status_code == 200
    with sessions()() as db:
        counters = {
            bucket.scope: bucket.count
            for bucket in db.scalars(
                select(RateLimitBucket).where(
                    RateLimitBucket.subject_hash.in_(
                        [digest("login_email", address), digest("login_ip", ip)]
                    )
                )
            )
        }
    assert counters == {"login_email": 0, "login_ip": 1}


def test_admin_revoke_disable_enable_audit_pagination_and_protected_admin():
    with admin_client() as admin, make_client() as user:
        address, user_id = register(user)
        assert login(user, address).status_code == 200
        api = f"/api/v1/admin/users/{user_id}"
        page = admin.get(
            "/api/v1/admin/users", params={"role": "USER", "search": address, "limit": 1}
        )
        assert page.json()["items"][0]["id"] == user_id
        assert admin.get(api).json()["email"] == address
        assert admin.get("/api/v1/admin/users/99999999999999999").status_code == 404
        mutation = {"reason_code": "SECURITY"}
        assert (
            admin.post(api + "/sessions/revoke", headers=csrf(admin), json=mutation).status_code
            == 200
        )
        assert user.get("/api/v1/auth/me").status_code == 401
        assert login(user, address).status_code == 200
        assert (
            admin.patch(
                api + "/status", json={**mutation, "status": "DISABLED"}, headers=csrf(admin)
            ).json()["status"]
            == "DISABLED"
        )
        assert user.get("/api/v1/auth/me").status_code == 401
        assert login(user, address).status_code == 401
        assert (
            admin.patch(
                api + "/status", json={**mutation, "status": "ACTIVE"}, headers=csrf(admin)
            ).status_code
            == 200
        )
        assert login(user, address).status_code == 200
        admin_id = admin.get("/api/v1/auth/me").json()["id"]
        assert (
            admin.patch(
                f"/api/v1/admin/users/{admin_id}/status",
                json={**mutation, "status": "DISABLED"},
                headers=csrf(admin),
            ).status_code
            == 403
        )
        events = admin.get(
            "/api/v1/admin/audit-events", params={"event_type": "USER_DISABLED", "limit": 100}
        ).json()["items"]
        assert any(
            event["target_id"] == user_id
            and event["actor_user_id"] == admin_id
            and event["metadata"]["reason_code"] == "SECURITY"
            for event in events
        )
        assert PASSWORD not in str(events)
        first = admin.get("/api/v1/admin/audit-events", params={"limit": 1}).json()
        second = admin.get(
            "/api/v1/admin/audit-events", params={"limit": 1, "cursor": first["next_cursor"]}
        ).json()
        assert int(first["items"][0]["id"]) > int(second["items"][0]["id"])


def test_disable_race_with_login_and_stale_mutation_are_fenced():
    with admin_client() as admin, make_client() as old, make_client() as concurrent:
        address, user_id = register(old)
        assert login(old, address).status_code == 200
        principal = authenticate(old.cookies["rr_session"])
        assert principal is not None
        barrier = Barrier(2)

        def disable():
            barrier.wait(5)
            return admin.patch(
                f"/api/v1/admin/users/{user_id}/status",
                headers=csrf(admin),
                json={
                    "status": "DISABLED",
                    "reason_code": "ACCOUNT_REVIEW",
                },
            ).status_code

        def sign_in():
            barrier.wait(5)
            return login(concurrent, address).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            disable_result = pool.submit(disable)
            login_result = pool.submit(sign_in)
            assert disable_result.result() == 200
            assert login_result.result() in (200, 401)
        assert concurrent.get("/api/v1/auth/me").status_code == 401
        with pytest.raises(ApiError, match="SESSION_EXPIRED"):
            update_profile(principal, ProfileUpdate(display_name="stale change"), "test-request")


def test_health_readiness_reflects_schema_and_live_is_separate(monkeypatch):
    import app.health as health

    with make_client() as client:
        assert client.get("/api/v1/health/ready").json() == {"status": "ready"}

        def unavailable():
            raise RuntimeError("wrong schema")

        monkeypatch.setattr(health, "database_status", unavailable)
        assert client.get("/api/v1/health/ready").status_code == 503
        assert client.get("/api/v1/health/live").json() == {"status": "live"}


def test_name_resolution_uses_pubchem_after_session_and_csrf_checks(monkeypatch):
    payload = b'{"PropertyTable":{"Properties":[{"CID":263,"SMILES":"CCCCO","Title":"1-Butanol"}]}}'
    opener = Mock()
    opener.open.return_value = BytesIO(payload)
    monkeypatch.setattr(structures, "build_opener", Mock(return_value=opener))
    path = "/api/v1/structures/resolve"
    data = {"name": "butan-1-ol"}

    with make_client() as client:
        assert client.post(path, json=data).status_code == 401
        address, _ = register(client)
        assert login(client, address).status_code == 200
        assert client.post(path, json=data).status_code == 403
        opener.open.assert_not_called()

        result = client.post(path, json=data, headers=csrf(client))

    assert result.status_code == 200
    assert result.json() == [
        {"cid": 263, "name": "1-Butanol", "smiles": "CCCCO", "source": "PUBCHEM"}
    ]
    opener.open.assert_called_once()
