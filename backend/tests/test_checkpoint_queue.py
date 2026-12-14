from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.db import engine, utc_now
from app.jobs import queue
from app.jobs import tables as t
from tests.test_mysql_api import admin_client, csrf, login, make_client, register

pytestmark = pytest.mark.integration
BASE = "/api/v1"


@pytest.fixture
def operators():
    assert settings().allow_test_db and settings().db_name == "retrorank_m1_test"
    identifiers = [str(uuid4()), str(uuid4())]
    with engine().begin() as db:
        bundle = (
            db.execute(
                select(t.compatibilities.c.bundle_hash).where(
                    t.compatibilities.c.status == "AVAILABLE"
                )
            )
            .scalars()
            .first()
        )
        assert bundle, "Run verified model registration on the isolated test database"
        assert not db.scalar(
            select(t.workers.c.id).where(
                t.workers.c.status.in_(("IDLE", "BUSY")),
                t.workers.c.heartbeat_at >= utc_now() - timedelta(seconds=25),
            )
        ), "Stop the test worker for deterministic lease tests"
        db.execute(
            insert(t.workers),
            [
                dict(
                    id=identifier,
                    status="IDLE",
                    bundle_hash=bundle,
                    runtime="queue integration",
                    heartbeat_at=utc_now(),
                )
                for identifier in identifiers
            ],
        )
    try:
        yield identifiers, bundle
    finally:
        with engine().begin() as db:
            db.execute(
                update(t.workers).where(t.workers.c.id.in_(identifiers)).values(status="STOPPED")
            )


@pytest.fixture
def reader(operators):
    with make_client() as client:
        address, _ = register(client)
        assert login(client, address).status_code == 200
        yield client
        history = client.get(BASE + "/jobs")
        for item in history.json().get("items", []):
            if item["status"] in {"QUEUED", "RUNNING"}:
                client.post(f"{BASE}/jobs/{item['id']}/cancel", headers=csrf(client))


def payload(reader):
    models = reader.get(BASE + "/models", params={"available": True}).json()
    model = next(row for row in models if row["arm"] == "augmented")
    records = reader.get(
        f"{BASE}/models/{model['id']}/inputs", params={"reaction_id": 45033}
    ).json()["items"]
    assert len(records) == 1 and records[0]["reaction_id"] == 45033
    return {
        "mode": "checkpoint",
        "benchmark_list_id": records[0]["benchmark_list_id"],
        "protocol_id": "primary",
        "seed": model["seed"],
        "arms": [model["arm"]],
    }


def send(reader, body, key=None):
    return reader.post(
        BASE + "/jobs", json=body, headers={**csrf(reader), "Idempotency-Key": key or uuid4().hex}
    )


def enqueue(reader, body=None):
    response = send(reader, body or payload(reader))
    assert response.status_code == 202, response.text
    return response.json()


def expire(lease):
    with engine().begin() as db:
        db.execute(
            update(t.jobs)
            .where(t.jobs.c.id == lease.id, t.jobs.c.lease_token == lease.token)
            .values(
                lease_expires_at=utc_now() - timedelta(seconds=1),
            )
        )


def make_due(job):
    with engine().begin() as db:
        db.execute(update(t.jobs).where(t.jobs.c.id == job).values(available_at=utc_now()))


def test_model_filters_idempotency_and_ownership(reader):
    chosen = payload(reader)
    available = reader.get(BASE + "/capabilities").json()
    assert available["checkpoint_available"] and not available["live_prediction_available"]
    assert any(
        item["status"] == "INCOMPATIBLE" and item["arm"] == "baseline"
        for item in available["models"]
    )
    key = uuid4().hex
    first = send(reader, chosen, key)
    assert first.status_code == 202, first.text
    identifier = first.json()["id"]
    assert first.headers["Location"].endswith(identifier)
    replay = send(reader, chosen, key)
    assert replay.status_code == 200 and replay.json()["id"] == identifier
    assert send(reader, {**chosen, "seed": 43}, key).status_code == 409
    assert send(reader, {**chosen, "arms": ["baseline"]}).status_code == 409
    assert send(reader, {**chosen, "benchmark_list_id": "99999"}).status_code == 409
    assert send(reader, {**chosen, "features": []}).status_code == 422
    assert reader.post(f"{BASE}/jobs/{identifier}/cancel").status_code == 403
    assert reader.get(f"{BASE}/jobs/{identifier}/results").status_code == 409
    assert reader.get(BASE + "/admin/jobs").status_code == 403
    assert reader.get(BASE + "/admin/workers").status_code == 403
    with make_client() as other:
        address, _ = register(other)
        assert login(other, address).status_code == 200
        for path in ("", "/events", "/results", "/comparison", "/export"):
            assert other.get(f"{BASE}/jobs/{identifier}{path}").status_code == 404
        assert (
            other.post(f"{BASE}/jobs/{identifier}/cancel", headers=csrf(other)).status_code == 404
        )
        assert other.delete(f"{BASE}/jobs/{identifier}", headers=csrf(other)).status_code == 404
    with admin_client() as admin:
        monitored = next(
            row
            for row in admin.get(BASE + "/admin/jobs").json()["items"]
            if row["id"] == identifier
        )
        assert not {"reaction_id", "score", "benchmark_list_id", "owner_user_id"} & monitored.keys()
        assert admin.get(f"{BASE}/jobs/{identifier}").status_code == 404
    cancelled = reader.post(f"{BASE}/jobs/{identifier}/cancel", headers=csrf(reader))
    assert cancelled.json()["status"] == "CANCELLED"
    assert reader.delete(f"{BASE}/jobs/{identifier}", headers=csrf(reader)).status_code == 204
    assert send(reader, chosen, key).status_code == 410


def test_owner_quota_and_history(reader):
    body = payload(reader)
    jobs = [enqueue(reader, body) for _ in range(3)]
    assert send(reader, body).status_code == 429
    page = reader.get(BASE + "/jobs", params={"status": "QUEUED", "limit": 2}).json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    next_page = reader.get(
        BASE + "/jobs", params={"status": "QUEUED", "limit": 2, "cursor": page["next_cursor"]}
    ).json()
    assert len(next_page["items"]) == 1
    assert {job["id"] for job in page["items"] + next_page["items"]} == {job["id"] for job in jobs}
    filtered = reader.get(BASE + "/jobs", params={"reaction_id": 45033}).json()["items"]
    assert {job["id"] for job in filtered} == {job["id"] for job in jobs}
    assert reader.get(BASE + "/jobs", params={"reaction_id": 0}).json()["items"] == []


def test_creation_rate_limit_counts_invalid_configuration_attempts(reader):
    body = {**payload(reader), "seed": 61}
    assert all(send(reader, body).status_code == 409 for _ in range(10))
    response = send(reader, body)
    assert response.status_code == 429 and int(response.headers["retry-after"]) > 0


def test_disabling_owner_cancels_queued_and_fences_running(reader, operators):
    workers, bundle = operators
    body = payload(reader)
    running, queued = enqueue(reader, body), enqueue(reader, body)
    lease = queue.claim(workers[0], bundle)
    assert lease and lease.id == running["id"]
    owner = reader.get(BASE + "/auth/me").json()["id"]
    with admin_client() as admin:
        response = admin.patch(
            f"{BASE}/admin/users/{owner}/status",
            headers=csrf(admin),
            json={"status": "DISABLED", "reason_code": "SECURITY"},
        )
        assert response.status_code == 200, response.text
    assert reader.get(BASE + "/jobs").status_code == 401
    assert not queue.publish(lease, [])
    with engine().connect() as db:
        found = dict(
            db.execute(
                select(t.jobs.c.id, t.jobs.c.status).where(
                    t.jobs.c.id.in_((running["id"], queued["id"]))
                )
            ).all()
        )
        assert found == {running["id"]: "CANCELLED", queued["id"]: "CANCELLED"}


def test_concurrent_claim_heartbeat_reap_and_stale_fence(reader, operators):
    workers, bundle = operators
    job = enqueue(reader)
    gate = Barrier(2)

    def concurrent(worker):
        gate.wait(timeout=5)
        return queue.claim(worker, bundle)

    with ThreadPoolExecutor(2) as threads:
        leases = list(threads.map(concurrent, workers))
    acquired = [lease for lease in leases if lease]
    assert len(acquired) == 1 and acquired[0].id == job["id"]
    first = acquired[0]
    assert queue.renew(first)
    expire(first)
    assert queue.reap() == 1 and not queue.renew(first)
    assert reader.get(f"{BASE}/jobs/{job['id']}").json()["status"] == "QUEUED"
    make_due(first.id)
    other = next(worker for worker in workers if worker != first.worker)
    second = queue.claim(other, bundle)
    assert second and second.token != first.token and second.attempt == 2
    assert not queue.publish(first, []) and not queue.stage(first, "LOADING_FROZEN")
    expire(second)
    assert queue.reap() == 1
    failed = reader.get(f"{BASE}/jobs/{job['id']}").json()
    assert (failed["status"], failed["error_code"]) == ("FAILED", "WORKER_LOST")


def test_cancel_running_cannot_publish_and_invalid_stage(reader, operators):
    workers, bundle = operators
    job = enqueue(reader)
    lease = queue.claim(workers[0], bundle)
    assert lease and lease.id == job["id"]
    with pytest.raises(ValueError, match="INVALID_STAGE_TRANSITION"):
        queue.stage(lease, "PERSISTING")
    reply = reader.post(f"{BASE}/jobs/{job['id']}/cancel", headers=csrf(reader)).json()
    assert reply["status"] == "RUNNING" and reply["cancel_requested"]
    assert not queue.publish(lease, [])
    assert reader.get(f"{BASE}/jobs/{job['id']}").json()["status"] == "CANCELLED"


def test_publication_rolls_back_whole_transaction(reader, operators):
    workers, bundle = operators
    job = enqueue(reader)
    lease = queue.claim(workers[0], bundle)
    assert lease and lease.id == job["id"]
    for stage in queue.STAGES[1:]:
        assert queue.stage(lease, stage)
    with engine().connect() as db:
        model_id = db.scalar(select(t.bindings.c.model_id).where(t.bindings.c.job_id == lease.id))
    with pytest.raises(IntegrityError):
        queue.publish(
            lease,
            [
                dict(
                    model_id=model_id,
                    reference_rank=1,
                    frozen_reference_rank=1,
                    runtime_ms=0,
                    timings={},
                    rankings=[
                        dict(prior_rank=1, rank=rank, score=float(rank)) for rank in range(1, 10)
                    ],
                )
            ],
        )
    with engine().connect() as db:
        assert (
            db.scalar(select(func.count()).select_from(t.runs).where(t.runs.c.job_id == lease.id))
            == 0
        )
    assert reader.get(f"{BASE}/jobs/{job['id']}").json()["status"] == "RUNNING"
    queue.fail(lease, "INFERENCE_FAILED")
