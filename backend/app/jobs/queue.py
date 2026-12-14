from dataclasses import dataclass
from datetime import timedelta
from math import isfinite
from uuid import uuid4

from sqlalchemy import and_, insert, or_, select, update
from sqlalchemy.engine import Connection

from app.benchmark.tables import lists
from app.db import engine, utc_now
from app.jobs import tables as t
from app.models import AccountStatus, User

TERMINAL = {"SUCCEEDED", "FAILED", "CANCELLED"}
ACTIVE = {"QUEUED", "RUNNING"}
LEASE_TIME = timedelta(seconds=60)
JOB_TIMEOUT = timedelta(minutes=5)
HEARTBEAT_SECONDS = 10
STAGES = ("VALIDATING", "LOADING_FROZEN", "LOADING_FEATURES", "RANKING", "PERSISTING")
ERROR_MESSAGES = {
    "WORKER_LOST": "Worker không còn giữ lease.",
    "JOB_TIMEOUT": "Tác vụ đã quá thời hạn xử lý.",
    "MODEL_UNAVAILABLE": "Model không khả dụng cho tác vụ này.",
    "ARTIFACT_CHANGED": "Artifact không khớp fingerprint đã xác minh.",
    "CANDIDATE_ALIGNMENT": "Danh sách ứng viên không khớp cache đã xác minh.",
    "NON_FINITE_SCORE": "Model sinh điểm không hữu hạn.",
    "INFERENCE_FAILED": "Không thể hoàn tất tác vụ inference.",
}


@dataclass(frozen=True)
class Lease:
    id: str
    owner: int
    list_id: int
    worker: str
    token: str
    attempt: int


def log_event(db, job_id: str, event: str, attempt: int, detail: dict | None = None) -> None:
    db.execute(insert(t.events).values(job_id=job_id, event=event, attempt=attempt, detail=detail))


def status_row(db, job_id, *, locked=False):
    stmt = select(t.jobs).where(t.jobs.c.id == job_id)
    return db.execute(stmt.with_for_update() if locked else stmt).mappings().first()


def clear_lease():
    return dict(lease_token=None, lease_expires_at=None, heartbeat_at=None, worker_id=None)


def terminal(db, row, status, error=None):
    moment = utc_now()
    db.execute(
        update(t.jobs)
        .where(t.jobs.c.id == row["id"])
        .values(
            status=status,
            stage=None,
            finished_at=moment,
            error_code=error,
            **clear_lease(),
        )
    )
    if row["status"] == "RUNNING":
        close_attempt(db, row, status, error, moment)
    log_event(db, row["id"], status, row["attempts"], {"error_code": error} if error else None)


def close_attempt(db, row, state, error, moment):
    db.execute(
        update(t.attempts)
        .where(
            t.attempts.c.job_id == row["id"],
            t.attempts.c.number == row["attempts"],
            t.attempts.c.finished_at.is_(None),
        )
        .values(finished_at=moment, outcome=state, error_code=error)
    )


def active_owner(db, owner_id, *, locked=False):
    query = select(User.status).where(User.id == owner_id)
    return db.scalar(query.with_for_update() if locked else query) == AccountStatus.ACTIVE


def cancel(db, row):
    if row["status"] == "QUEUED":
        terminal(db, row, "CANCELLED")
    elif row["status"] == "RUNNING" and not row["cancel_requested"]:
        db.execute(update(t.jobs).where(t.jobs.c.id == row["id"]).values(cancel_requested=True))
        log_event(db, row["id"], "CANCEL_REQUESTED", row["attempts"])


def cancel_user_jobs(db, owner: int):
    rows = db.execute(
        select(t.jobs)
        .where(
            t.jobs.c.owner_user_id == owner,
            t.jobs.c.status.in_(ACTIVE),
        )
        .order_by(t.jobs.c.id)
        .with_for_update()
    ).mappings()
    for row in rows:
        cancel(db, row)


def claim(worker_id: str, bundle_hash: str) -> Lease | None:
    with engine().begin() as db:
        now = utc_now()
        permitted_lists = select(t.inputs.c.list_id).where(t.inputs.c.bundle_hash == bundle_hash)
        item = (
            db.execute(
                select(t.jobs)
                .where(
                    t.jobs.c.status == "QUEUED",
                    t.jobs.c.available_at <= now,
                    t.jobs.c.deadline_at > now,
                    t.jobs.c.deleted_at.is_(None),
                    t.jobs.c.benchmark_list_id.in_(permitted_lists),
                )
                .order_by(t.jobs.c.available_at, t.jobs.c.created_at, t.jobs.c.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .first()
        )
        if item is None:
            return None
        if item["cancel_requested"] or not active_owner(db, item["owner_user_id"]):
            terminal(db, item, "CANCELLED")
            return None
        if item["attempts"] >= item["max_attempts"]:
            terminal(db, item, "FAILED", "WORKER_LOST")
            return None
        attempt = item["attempts"] + 1
        token = str(uuid4())
        db.execute(
            update(t.jobs)
            .where(t.jobs.c.id == item["id"])
            .values(
                status="RUNNING",
                stage="VALIDATING",
                worker_id=worker_id,
                attempts=attempt,
                started_at=item["started_at"] or now,
                lease_token=token,
                heartbeat_at=now,
                lease_expires_at=min(now + LEASE_TIME, item["deadline_at"]),
                error_code=None,
            )
        )
        db.execute(
            insert(t.attempts).values(
                job_id=item["id"],
                number=attempt,
                worker_id=worker_id,
                lease_token=token,
                started_at=now,
            )
        )
        log_event(db, item["id"], "VALIDATING", attempt)
        return Lease(
            item["id"], item["owner_user_id"], item["benchmark_list_id"], worker_id, token, attempt
        )


def renew(lease: Lease) -> bool:
    with engine().begin() as db:
        now = utc_now()
        row = status_row(db, lease.id, locked=True)
        if not current(row, lease, now) or row["cancel_requested"]:
            return False
        db.execute(
            update(t.jobs)
            .where(t.jobs.c.id == lease.id)
            .values(
                lease_expires_at=min(now + LEASE_TIME, row["deadline_at"]),
                heartbeat_at=now,
            )
        )
        return True


def current(row, lease: Lease, now) -> bool:
    return bool(
        row
        and row["status"] == "RUNNING"
        and row["owner_user_id"] == lease.owner
        and row["benchmark_list_id"] == lease.list_id
        and row["worker_id"] == lease.worker
        and row["lease_token"] == lease.token
        and row["attempts"] == lease.attempt
        and row["lease_expires_at"] > now
        and row["deadline_at"] > now
    )


def fenced(db: Connection, lease: Lease):
    allowed = active_owner(db, lease.owner, locked=True)
    row = status_row(db, lease.id, locked=True)
    if not current(row, lease, utc_now()):
        return None
    if row["cancel_requested"] or not allowed:
        terminal(db, row, "CANCELLED")
        return None
    return row


def stage(lease: Lease, next_stage: str) -> bool:
    with engine().begin() as db:
        row = fenced(db, lease)
        if row is None:
            return False
        if STAGES.index(next_stage) != STAGES.index(row["stage"]) + 1:
            raise ValueError("INVALID_STAGE_TRANSITION")
        db.execute(update(t.jobs).where(t.jobs.c.id == lease.id).values(stage=next_stage))
        log_event(db, lease.id, next_stage, lease.attempt)
        return True


def retry_or_fail(db, row, error, now, retryable=True):
    if row["cancel_requested"] or not active_owner(db, row["owner_user_id"]):
        terminal(db, row, "CANCELLED")
    elif row["deadline_at"] <= now:
        terminal(db, row, "FAILED", "JOB_TIMEOUT")
    elif (
        retryable
        and row["attempts"] < row["max_attempts"]
        and now + timedelta(seconds=2) < row["deadline_at"]
    ):
        close_attempt(db, row, "RETRY", error, now)
        db.execute(
            update(t.jobs)
            .where(t.jobs.c.id == row["id"])
            .values(
                status="QUEUED",
                stage=None,
                available_at=now + timedelta(seconds=2),
                error_code=None,
                **clear_lease(),
            )
        )
        log_event(db, row["id"], "REQUEUED", row["attempts"], {"error_code": error})
    else:
        terminal(db, row, "FAILED", error)


def fail(lease: Lease, code: str, *, retryable=False) -> bool:
    with engine().begin() as db:
        row = fenced(db, lease)
        if row is None:
            return False
        retry_or_fail(db, row, code, utc_now(), retryable)
        return True


def reap() -> int:
    with engine().begin() as db:
        now = utc_now()
        rows = (
            db.execute(
                select(t.jobs)
                .where(
                    or_(
                        and_(t.jobs.c.status == "RUNNING", t.jobs.c.lease_expires_at <= now),
                        and_(t.jobs.c.status.in_(ACTIVE), t.jobs.c.deadline_at <= now),
                    )
                )
                .order_by(t.jobs.c.id)
                .limit(20)
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .all()
        )
        for row in rows:
            retry_or_fail(db, row, "WORKER_LOST", now)
        return len(rows)


def publish(lease: Lease, outputs: list[dict]) -> bool:
    with engine().begin() as db:
        row = fenced(db, lease)
        if row is None:
            return False
        models = set(
            db.scalars(select(t.bindings.c.model_id).where(t.bindings.c.job_id == lease.id))
        )
        if (
            row["stage"] != "PERSISTING"
            or not models
            or models != {item["model_id"] for item in outputs}
            or len(models) != len(outputs)
        ):
            raise ValueError("INVALID_PUBLICATION")
        expected_count = db.scalar(
            select(lists.c.candidate_count).where(lists.c.id == lease.list_id)
        )
        for output in outputs:
            candidate_scores = output["rankings"]
            if (
                not candidate_scores
                or len(candidate_scores) != expected_count
                or any(not isfinite(item["score"]) for item in candidate_scores)
            ):
                raise ValueError("INVALID_SCORE")
            run_id = db.execute(
                insert(t.runs).values(
                    job_id=lease.id,
                    benchmark_list_id=lease.list_id,
                    attempt_number=lease.attempt,
                    **{key: value for key, value in output.items() if key != "rankings"},
                )
            ).inserted_primary_key[0]
            db.execute(
                insert(t.rankings),
                [
                    dict(item, run_id=run_id, benchmark_list_id=lease.list_id)
                    for item in candidate_scores
                ],
            )
        if not current(row, lease, utc_now()):
            raise ValueError("LEASE_EXPIRED_DURING_PUBLICATION")
        terminal(db, row, "SUCCEEDED")
        return True
