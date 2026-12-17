from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from app.admin.router import decimal_id
from app.auth.dependencies import require_admin
from app.auth.service import Principal
from app.errors import ApiError
from app.models import AccountStatus, Role
from app.schemas import AuditView, Registration, UserView
from app.security import (
    hash_password,
    normalize_email,
    random_token,
    session_active,
    valid_token,
    verify_password,
)


def test_argon2id_salted_hash_and_verify():
    source = "Một mật khẩu có spaces"
    encoded = hash_password(source)
    assert encoded.startswith("$argon2id$")
    assert encoded != hash_password(source)
    assert verify_password(encoded, source)
    assert not verify_password(encoded, source + " ")


@pytest.mark.parametrize(
    ("age", "seconds_to_expiry", "revoked", "expected"),
    [(90, 120, False, True), (120, 120, False, False), (1, 0, False, False), (1, 120, True, False)],
)
def test_session_lifecycle(age, seconds_to_expiry, revoked, expected):
    now = datetime(2026, 11, 30)
    assert (
        session_active(
            now,
            now - timedelta(seconds=age),
            now + timedelta(seconds=seconds_to_expiry),
            now if revoked else None,
            120,
        )
        is expected
    )


def test_identity_normalization_without_provider_specific_rewrite():
    assert normalize_email(" Name.Foo+One@EXAMPLE.COM ") == (
        "Name.Foo+One@example.com",
        "name.foo+one@example.com",
    )


@pytest.mark.parametrize("extra", [{"role": "ADMIN"}, {"status": "DISABLED"}, {"owner_id": "2"}])
def test_registration_rejects_privileged_fields(extra):
    with pytest.raises(ValidationError):
        Registration(
            email="person@example.com", display_name="Tester", password="StrongPassPhrase8", **extra
        )


def test_registration_enforces_password_and_name_policy():
    with pytest.raises(ValidationError):
        Registration(email="person@example.com", display_name=" ", password="short")
    with pytest.raises(ValidationError):
        Registration(
            email="person@example.com", display_name="Tester", password="SomeLongPassword\n"
        )


def test_audit_view_preserves_string_response_for_model_metadata():
    event = AuditView(
        id="1",
        actor_user_id=None,
        actor_kind="CLI",
        event_type="MODEL_REGISTERED",
        target_type="RESEARCH_RELEASE",
        target_id="1",
        request_id=None,
        outcome="SUCCESS",
        metadata={"arms": ["augmented"], "verified_inputs": 3556, "bundle_sha256": "digest"},
        created_at=datetime(2026, 11, 30),
    )

    assert event.metadata == {
        "arms": '["augmented"]',
        "verified_inputs": "3556",
        "bundle_sha256": "digest",
    }


@pytest.mark.parametrize(("role", "allowed"), [(Role.USER, False), (Role.ADMIN, True)])
def test_role_guard(role, allowed):
    principal = Principal(
        UserView(
            id="1",
            display_name="Test",
            email="a@example.com",
            role=role,
            status=AccountStatus.ACTIVE,
        ),
        user_id=1,
        session_id=2,
        csrf_hash=b"x" * 32,
    )
    if allowed:
        assert require_admin(principal) is principal
    else:
        with pytest.raises(ApiError, match="FORBIDDEN") as failure:
            require_admin(principal)
        assert failure.value.status == 403


def test_opaque_token_and_bigint_bounds():
    tokens = {random_token() for _ in range(30)}
    assert len(tokens) == 30 and all(valid_token(token) for token in tokens)
    assert decimal_id(str(2**64 - 1)) == 2**64 - 1
    with pytest.raises(ApiError, match="VALIDATION_ERROR"):
        decimal_id(str(2**64))
