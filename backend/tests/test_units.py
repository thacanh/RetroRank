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


def test_live_expansion_supports_arbitrary_smiles_and_fallback_labels(monkeypatch):
    import json
    from io import BytesIO
    from urllib.error import HTTPError

    from app import structures
    from app.live_targets import (
        AUGMENTED_CHECKPOINT_SHA256,
        BASELINE_CHECKPOINT_SHA256,
        GENERATOR_VERSION,
        MODEL_SHA256,
        RERANK_BUNDLE,
        RERANK_SEED,
        RERANK_VERSION,
        TEMPLATES_SHA256,
    )

    class FakeReply(BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    class FakeOpener:
        def __init__(self, payload: bytes | Exception):
            self.payload = payload
            self.last_request = None

        def open(self, request, timeout=0):
            self.last_request = request
            if isinstance(self.payload, Exception):
                raise self.payload
            return FakeReply(self.payload)

    valid_payload = {
        "product_smiles": "CC(C)Cc1ccc(C(C)C(=O)O)cc1",
        "model_sha256": MODEL_SHA256,
        "templates_sha256": TEMPLATES_SHA256,
        "generator_version": GENERATOR_VERSION,
        "rerank_bundle": RERANK_BUNDLE,
        "rerank_seed": RERANK_SEED,
        "rerank_version": RERANK_VERSION,
        "baseline_checkpoint_sha256": BASELINE_CHECKPOINT_SHA256,
        "augmented_checkpoint_sha256": AUGMENTED_CHECKPOINT_SHA256,
        "rerank_ms": 48.2,
        "candidates": [
            {
                "precursors": ["CC(=O)O", "CC(C)Cc1ccc(C(C)C=O)cc1"],
                "policy_score": 0.25,
                "baseline_rank": 1,
                "baseline_score": -1.2,
                "augmented_rank": 1,
                "augmented_score": 0.35,
            }
        ],
    }
    opener = FakeOpener(json.dumps(valid_payload).encode())
    monkeypatch.setattr(
        structures,
        "settings",
        lambda: type("Cfg", (), {"live_model_url": "http://live-model:8090"})(),
    )
    monkeypatch.setattr(structures, "build_opener", lambda *_: opener)
    result = structures.request_expansion("CC(C)Cc1ccc(C(C)C(=O)O)cc1")
    assert len(result.candidates) == 1
    assert result.candidates[0].baseline_rank == 1 and result.candidates[0].augmented_rank == 1
    assert [structures.precursor_label(item, i) for i, item in enumerate(result.candidates[0].precursors, 1)] == [
        "Axit axetic",
        "Tiền chất 2",
    ]
    assert opener.last_request.full_url.endswith("/v1/expand")

    stale = {**valid_payload, "generator_version": "other"}
    monkeypatch.setattr(structures, "build_opener", lambda *_: FakeOpener(json.dumps(stale).encode()))
    with pytest.raises(ApiError, match="LIVE_MODEL_UNAVAILABLE"):
        structures.request_expansion("CC(C)Cc1ccc(C(C)C(=O)O)cc1")

    wrong_rerank = {**valid_payload, "rerank_version": "other"}
    monkeypatch.setattr(structures, "build_opener", lambda *_: FakeOpener(json.dumps(wrong_rerank).encode()))
    with pytest.raises(ApiError, match="LIVE_MODEL_UNAVAILABLE"):
        structures.request_expansion("CC(C)Cc1ccc(C(C)C(=O)O)cc1")

    invalid_opener = FakeOpener(
        HTTPError("http://live-model:8090/v1/expand", 422, "Unprocessable", {}, BytesIO(b"{}"))
    )
    monkeypatch.setattr(structures, "build_opener", lambda *_: invalid_opener)
    with pytest.raises(ApiError, match="INVALID_SMILES") as failure:
        structures.request_expansion("not-a-smiles")
    assert failure.value.status == 422


def test_generator_cache_key_depends_on_structure_and_generator_contract(monkeypatch):
    from app.cache import service

    base = service.generator_key("CCCCO")
    assert len(base) == 64 and base == service.generator_key("CCCCO")
    assert base != service.generator_key("CCCO")
    monkeypatch.setattr(service, "SEARCH_CONFIG", {**service.SEARCH_CONFIG, "max_candidates": 5})
    assert service.generator_key("CCCCO") != base
    monkeypatch.undo()
    monkeypatch.setattr(service, "GENERATOR_VERSION", "aizynthfinder-next")
    assert service.generator_key("CCCCO") != base
    monkeypatch.undo()
    monkeypatch.setattr(service, "PREPROCESSING_VERSION", "rdkit-next")
    assert service.generator_key("CCCCO") != base
    monkeypatch.undo()
    monkeypatch.setattr(service, "RERANK_VERSION", "rerank-next")
    assert service.generator_key("CCCCO") != base


def test_candidate_hash_is_order_and_score_sensitive():
    from app.cache.service import GeneratedCandidate, candidate_hash

    items = [
        GeneratedCandidate(["CC(=O)O", "CCO"], 0.5, 1, -1.0, 2, 0.1),
        GeneratedCandidate(["CC(=O)Cl", "CCO"], 0.25, 2, -2.0, 1, 0.5),
    ]
    assert candidate_hash(items) == candidate_hash(list(items))
    assert candidate_hash(items) != candidate_hash(items[::-1])
    changed = [items[0], GeneratedCandidate(["CC(=O)Cl", "CCO"], 0.25, 2, -2.0, 1, 0.5001)]
    assert candidate_hash(items) != candidate_hash(changed)

