from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import and_, func, insert, or_, select, update

from app.auth.rate_limit import reserve
from app.auth.service import Principal, locked_principal
from app.benchmark import tables as b
from app.db import sessions, utc_now
from app.errors import ApiError
from app.jobs import queue, registry
from app.jobs import tables as t
from app.jobs.schemas import (
    AdminJobView,
    BenchmarkContext,
    Capabilities,
    EventView,
    InputView,
    JobView,
    ModelView,
    Monitor,
    ResultView,
    RunView,
    Submission,
    WorkerView,
)
from app.ml import contract as c
from app.models import ActorKind, AuditEvent, Outcome
from app.schemas import Page

NO_JOB = ("JOB_NOT_FOUND", "Không tìm thấy tác vụ.")


def utc_fields(row):
    return {
        key: value.replace(tzinfo=UTC) if isinstance(value, datetime) else value
        for key, value in row.items()
    }


def model_view(row, running: bool) -> ModelView:
    evidence = row["evidence"]
    verified = row["status"] == "AVAILABLE"
    available = verified and running
    reason = (
        None
        if available
        else (
            "WORKER_UNAVAILABLE"
            if verified
            else "MODEL_PARITY_FAILED"
            if row["status"] == "INCOMPATIBLE"
            else "NOT_VERIFIED"
        )
    )
    arm = evidence["arms"][row["arm"]] if evidence else None
    columns = arm["columns"] if arm else []
    return ModelView.model_validate(
        {
            **row,
            "id": str(row["id"]),
            "release_id": str(row["release_id"]),
            "status": "AVAILABLE"
            if available
            else "VERIFIED"
            if verified
            else row["status"] or "UNVERIFIED",
            "available": available,
            "reason": reason,
            "feature_columns": [evidence["feature_names"][i] for i in columns] if evidence else [],
            "verified_inputs": evidence["compared_common_covered"] if verified else None,
            "family": "RankerMLP" if arm else None,
            "agreement": {
                "cohort": "historical_own_covered",
                "reactions": evidence["compared_own_covered"],
                "full_order_matches": arm["matching_full_order"],
                "reference_rank_matches": arm["matching_reference_rank"],
                "scores": arm["score_count"],
                "scores_inside_tolerance": arm["score_count"] - arm["scores_outside_tolerance"],
                "score_tolerance": evidence["score_tolerance"],
                "verified_at": row["verified_at"].replace(tzinfo=UTC),
            }
            if arm
            else None,
        }
    )


def models(available_only=False, model_id=None):
    with sessions()() as db:
        rows = registry.model_summary(db, available_only=available_only, model_id=model_id)
        live = {
            bundle: registry.runtime(db, bundle)
            for bundle in {row["bundle_hash"] for row in rows if row["bundle_hash"]}
        }
        views = [model_view(row, live.get(row["bundle_hash"], False)) for row in rows]
        return [item for item in views if item.available] if available_only else views


def capabilities() -> Capabilities:
    scope = models()
    enabled = any(item.available for item in scope)
    registered = any(item.status == "VERIFIED" for item in scope)
    reason = None if enabled else "WORKER_UNAVAILABLE" if registered else "NO_VERIFIED_MODEL"
    return Capabilities(
        checkpoint_available=enabled,
        reason=reason,
        worker_status="READY" if enabled else "UNAVAILABLE",
        models=scope,
    )


def compatible_inputs(model_id, exact, cursor, limit, *, canonical_product: str | None = None):
    with sessions()() as db:
        model = next(iter(registry.model_summary(db, model_id=model_id)), None)
        if not model:
            raise ApiError(404, "MODEL_NOT_FOUND", "Không tìm thấy model.")
        if model["status"] != "AVAILABLE":
            return Page[InputView](items=[], next_cursor=None, has_more=False)
        query = (
            select(
                b.lists.c.id.label("benchmark_list_id"),
                b.reactions.c.source_reaction_id.label("reaction_id"),
                b.lists.c.candidate_count,
                b.pools.c.code.label("pool"),
                b.lists.c.release_id,
                b.releases.c.version.label("release"),
            )
            .select_from(b.lists)
            .join(t.inputs, t.inputs.c.list_id == b.lists.c.id)
            .join(b.reactions, b.reactions.c.id == b.lists.c.reaction_id)
            .join(b.pools, b.pools.c.id == b.lists.c.pool_id)
            .join(b.releases, b.releases.c.id == b.lists.c.release_id)
            .where(
                t.inputs.c.bundle_hash == model["bundle_hash"],
                b.lists.c.release_id == model["release_id"],
                b.pools.c.code == model["pool"],
                b.releases.c.status == "PUBLISHED",
            )
        )
        if exact is not None:
            query = query.where(b.reactions.c.source_reaction_id == exact)
        if canonical_product is not None:
            query = query.join(b.molecules, b.molecules.c.id == b.reactions.c.product_id).where(
                b.molecules.c.canonical_sha256 == sha256(canonical_product.encode()).digest(),
                b.molecules.c.canonical_smiles == canonical_product,
            )
        if cursor is not None:
            query = query.where(b.reactions.c.source_reaction_id > cursor)
        rows = (
            db.execute(query.order_by(b.reactions.c.source_reaction_id).limit(limit + 1))
            .mappings()
            .all()
        )
        return Page[InputView](
            items=[
                InputView.model_validate(
                    {
                        **item,
                        "benchmark_list_id": str(item["benchmark_list_id"]),
                        "release_id": str(item["release_id"]),
                    }
                )
                for item in rows[:limit]
            ],
            next_cursor=str(rows[limit - 1]["reaction_id"]) if len(rows) > limit else None,
            has_more=len(rows) > limit,
        )


def job_query():
    return (
        select(
            t.jobs,
            b.reactions.c.source_reaction_id.label("reaction_id"),
            b.pools.c.code.label("pool"),
            b.releases.c.version.label("release"),
        )
        .join(b.lists, b.lists.c.id == t.jobs.c.benchmark_list_id)
        .join(b.reactions, b.reactions.c.id == b.lists.c.reaction_id)
        .join(b.pools, b.pools.c.id == b.lists.c.pool_id)
        .join(b.releases, b.releases.c.id == b.lists.c.release_id)
    )


def owned_job(db, owner: int, identifier: str, *, locked=False):
    base = select(t.jobs) if locked else job_query()
    query = base.where(
        t.jobs.c.id == identifier, t.jobs.c.owner_user_id == owner, t.jobs.c.deleted_at.is_(None)
    )
    row = db.execute(query.with_for_update() if locked else query).mappings().first()
    if not row:
        raise ApiError(404, *NO_JOB)
    return row


def job_view(row) -> JobView:
    return JobView.model_validate(
        {
            **utc_fields(row),
            "configuration": row["requested_config"],
            "error_message": queue.ERROR_MESSAGES.get(row["error_code"]),
        }
    )


def audit_job(db, principal, identifier, event):
    db.execute(
        insert(AuditEvent.__table__).values(
            actor_user_id=principal.user_id,
            actor_kind=ActorKind(principal.user.role.value),
            target_type="JOB",
            target_id=identifier,
            event_type=event,
            outcome=Outcome.SUCCESS,
            request_id=uuid4().hex,
        )
    )


def submit(principal: Principal, data: Submission, key: str):
    body = data.model_dump()
    digest = bytes.fromhex(c.fingerprint(body))
    with sessions().begin() as db:
        locked_principal(db, principal)
        previous = (
            db.execute(
                select(t.jobs).where(
                    t.jobs.c.owner_user_id == principal.user_id,
                    t.jobs.c.request_key == key,
                )
            )
            .mappings()
            .first()
        )
        if previous:
            if previous["request_hash"] != digest:
                raise ApiError(
                    409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key đã dùng cho cấu hình khác."
                )
            if previous["deleted_at"]:
                raise ApiError(410, "JOB_DELETED", "Tác vụ đã được ẩn khỏi lịch sử.")
            return job_view(owned_job(db, principal.user_id, previous["id"])), False
        reserve([("job_submit", str(principal.user_id), 60, 10)])
        if (
            db.scalar(
                select(func.count())
                .select_from(t.jobs)
                .where(
                    t.jobs.c.owner_user_id == principal.user_id,
                    t.jobs.c.status.in_(queue.ACTIVE),
                )
            )
            >= 3
        ):
            raise ApiError(429, "JOB_QUOTA", "Tối đa ba tác vụ đang chờ hoặc chạy.")
        input_row = registry.input_source(db, int(data.benchmark_list_id))
        if not input_row:
            raise ApiError(
                409, "CHECKPOINT_INPUT_UNAVAILABLE", "Danh sách ứng viên chưa được xác minh."
            )
        choices = [
            row
            for row in registry.model_summary(db, available_only=True)
            if row["release_id"] == input_row["release_id"]
            and row["pool"] == input_row["pool"]
            and row["protocol"] == data.protocol_id
            and row["seed"] == data.seed
            and row["bundle_hash"] == input_row["bundle_hash"]
            and row["arm"] in data.arms
        ]
        if {row["arm"] for row in choices} != set(data.arms):
            raise ApiError(409, "MODEL_UNAVAILABLE", "Cấu hình model chưa vượt qua xác minh.")
        if not registry.runtime(db, input_row["bundle_hash"]):
            raise ApiError(503, "WORKER_UNAVAILABLE", "Worker checkpoint chưa sẵn sàng.")
        identifier = str(uuid4())
        now = utc_now()
        db.execute(
            insert(t.jobs).values(
                id=identifier,
                owner_user_id=principal.user_id,
                benchmark_list_id=input_row["id"],
                mode=body["mode"],
                request_key=key,
                request_hash=digest,
                requested_config=body,
                status="QUEUED",
                available_at=now,
                created_at=now,
                deadline_at=now + queue.JOB_TIMEOUT,
            )
        )
        db.execute(
            insert(t.bindings),
            [
                dict(
                    job_id=identifier,
                    model_id=row["id"],
                    arm=row["arm"],
                    bundle_hash=row["bundle_hash"],
                    provenance={
                        "checkpoint_sha256": row["checkpoint_sha256"],
                        "normalizer_sha256": row["normalizer_sha256"],
                        "source_cache_sha256": c.SOURCE_CACHE_SHA,
                        "portable_cache_sha256": row["cache_sha256"],
                        "structure_sha256": c.STRUCTURE_SHA,
                        "bundle_sha256": row["bundle_hash"],
                        "source_protocol": row["source_protocol"],
                        "git_commit": c.COMMIT,
                        "version": row["version"],
                        "arm": row["arm"],
                        "seed": row["seed"],
                        "pool": row["pool"],
                        "feature_columns": [c.FEATURE_NAMES[i] for i in c.COLUMNS[row["arm"]]],
                        "verification": row["evidence"]["arms"][row["arm"]],
                        "runtime": row["evidence"]["runtime"],
                    },
                )
                for row in choices
            ],
        )
        queue.log_event(db, identifier, "QUEUED", 0)
        return job_view(owned_job(db, principal.user_id, identifier)), True


def get(principal, identifier):
    with sessions()() as db:
        return job_view(owned_job(db, principal.user_id, identifier))


def list_jobs(
    principal, status, identifier, model_id, after, before, cursor, limit, reaction_id=None
):
    with sessions()() as db:
        owner = principal.user_id
        query = job_query().where(t.jobs.c.owner_user_id == owner, t.jobs.c.deleted_at.is_(None))
        if status:
            query = query.where(t.jobs.c.status == status)
        if identifier:
            query = query.where(t.jobs.c.id == identifier)
        if reaction_id is not None:
            query = query.where(b.reactions.c.source_reaction_id == reaction_id)
        if model_id:
            query = query.where(
                t.jobs.c.id.in_(
                    select(t.bindings.c.job_id).where(t.bindings.c.model_id == model_id)
                )
            )
        for column_bound, operator in (
            (after, t.jobs.c.created_at.__ge__),
            (before, t.jobs.c.created_at.__le__),
        ):
            if column_bound:
                query = query.where(operator(column_bound.astimezone(UTC).replace(tzinfo=None)))
        query = cursor_filter(db, query, cursor, owner=owner)
        rows = (
            db.execute(
                query.order_by(t.jobs.c.created_at.desc(), t.jobs.c.id.desc()).limit(limit + 1)
            )
            .mappings()
            .all()
        )
        more = len(rows) > limit
        return Page[JobView](
            items=[job_view(row) for row in rows[:limit]],
            next_cursor=rows[limit - 1]["id"] if more else None,
            has_more=more,
        )


def cursor_filter(db, query, cursor, owner=None):
    if cursor is None:
        return query
    seek = select(t.jobs.c.created_at).where(t.jobs.c.id == cursor)
    if owner is not None:
        seek = seek.where(t.jobs.c.owner_user_id == owner)
    anchor = db.scalar(seek)
    if not anchor:
        raise ApiError(422, "CURSOR_INVALID", "Cursor không hợp lệ.")
    return query.where(
        or_(t.jobs.c.created_at < anchor, and_(t.jobs.c.created_at == anchor, t.jobs.c.id < cursor))
    )


def events(principal, identifier, cursor, limit):
    with sessions()() as db:
        owned_job(db, principal.user_id, identifier)
        stmt = select(t.events).where(t.events.c.job_id == identifier)
        if cursor is not None:
            stmt = stmt.where(t.events.c.id > cursor)
        records = db.execute(stmt.order_by(t.events.c.id).limit(limit + 1)).mappings().all()
        more = len(records) > limit
        return Page[EventView](
            items=[
                EventView.model_validate({**utc_fields(row), "id": str(row["id"])})
                for row in records[:limit]
            ],
            next_cursor=str(records[limit - 1]["id"]) if more else None,
            has_more=more,
        )


def mutate(principal, identifier, *, hide=False):
    with sessions().begin() as db:
        locked_principal(db, principal)
        row = owned_job(db, principal.user_id, identifier, locked=True)
        if hide:
            if row["status"] not in queue.TERMINAL:
                raise ApiError(409, "JOB_ACTIVE", "Chỉ ẩn tác vụ đã kết thúc.")
            db.execute(update(t.jobs).where(t.jobs.c.id == identifier).values(deleted_at=utc_now()))
            audit_job(db, principal, identifier, "JOB_HIDDEN")
            return None
        if row["status"] not in queue.ACTIVE:
            raise ApiError(409, "JOB_TERMINAL", "Tác vụ đã kết thúc.")
        if not row["cancel_requested"]:
            queue.cancel(db, row)
            audit_job(db, principal, identifier, "JOB_CANCEL_REQUESTED")
        return job_view(owned_job(db, principal.user_id, identifier))


def results(principal, identifier):
    with sessions()() as db:
        job = owned_job(db, principal.user_id, identifier)
        if job["status"] != "SUCCEEDED":
            raise ApiError(409, "RESULT_UNAVAILABLE", "Tác vụ chưa có kết quả.")
        runs = (
            db.execute(
                select(t.runs, t.bindings.c.provenance, t.bindings.c.arm)
                .join(
                    t.bindings,
                    and_(
                        t.bindings.c.job_id == t.runs.c.job_id,
                        t.bindings.c.model_id == t.runs.c.model_id,
                    ),
                )
                .where(t.runs.c.job_id == identifier)
                .order_by(t.bindings.c.arm)
            )
            .mappings()
            .all()
        )
        details = (
            db.execute(
                select(t.rankings, b.candidates.c.reactants_smiles, b.candidates.c.prior)
                .join(
                    b.candidates,
                    and_(
                        b.candidates.c.list_id == t.rankings.c.benchmark_list_id,
                        b.candidates.c.prior_rank == t.rankings.c.prior_rank,
                    ),
                )
                .where(t.rankings.c.run_id.in_([item["id"] for item in runs]))
                .order_by(t.rankings.c.run_id, t.rankings.c.rank)
            )
            .mappings()
            .all()
        )
        scope = (
            db.execute(
                select(
                    b.lists.c.release_id,
                    b.reactions.c.product_smiles,
                    b.reactions.c.reference_smiles,
                    b.molecules.c.canonical_smiles.label("canonical_product"),
                    b.ranks.c.prior_rank.label("prior_reference_rank"),
                    b.ranks.c.baseline_rank.label("baseline_reference_rank"),
                    b.ranks.c.augmented_rank.label("augmented_reference_rank"),
                )
                .select_from(b.lists)
                .join(b.reactions, b.reactions.c.id == b.lists.c.reaction_id)
                .join(b.molecules, b.molecules.c.id == b.reactions.c.product_id)
                .join(
                    b.protocols,
                    and_(
                        b.protocols.c.release_id == b.lists.c.release_id,
                        b.protocols.c.code == job["requested_config"]["protocol_id"],
                    ),
                )
                .outerjoin(
                    b.ranks,
                    and_(
                        b.ranks.c.list_id == b.lists.c.id,
                        b.ranks.c.protocol_id == b.protocols.c.id,
                        b.ranks.c.seed == job["requested_config"]["seed"],
                    ),
                )
                .where(b.lists.c.id == job["benchmark_list_id"])
            )
            .mappings()
            .one()
        )
        return ResultView(
            job=job_view(job),
            benchmark=BenchmarkContext.model_validate(
                {**scope, "release_id": str(scope["release_id"])}
            ),
            runs=[
                RunView.model_validate(
                    {
                        **utc_fields(item),
                        "model_id": str(item["model_id"]),
                        "rankings": [
                            {**row, "rank_change": row["prior_rank"] - row["rank"]}
                            for row in details
                            if row["run_id"] == item["id"]
                        ],
                    }
                )
                for item in runs
            ],
        )


def workers():
    with sessions()() as db:
        rows = (
            db.execute(select(t.workers).order_by(t.workers.c.heartbeat_at.desc()).limit(30))
            .mappings()
            .all()
        )
        cutoff = utc_now() - registry.WORKER_MAX_AGE
        return [
            WorkerView.model_validate(
                {
                    **utc_fields(row),
                    "status": "OFFLINE"
                    if row["heartbeat_at"] < cutoff and row["status"] != "STOPPED"
                    else row["status"],
                }
            )
            for row in rows
        ]


def monitor(status, cursor, limit):
    with sessions()() as db:
        recovery = (
            select(func.count())
            .where(t.events.c.job_id == t.jobs.c.id, t.events.c.event == "REQUEUED")
            .scalar_subquery()
        )
        query = select(t.jobs, recovery.label("recovery_events"))
        if status:
            query = query.where(t.jobs.c.status == status)
        query = cursor_filter(db, query, cursor)
        rows = (
            db.execute(
                query.order_by(t.jobs.c.created_at.desc(), t.jobs.c.id.desc()).limit(limit + 1)
            )
            .mappings()
            .all()
        )
        counts = dict(
            db.execute(select(t.jobs.c.status, func.count()).group_by(t.jobs.c.status)).all()
        )
        return Monitor(
            counts=counts,
            items=[
                AdminJobView.model_validate(
                    {
                        **utc_fields(row),
                        "duration_ms": (row["finished_at"] - row["started_at"]).total_seconds()
                        * 1000
                        if row["finished_at"] and row["started_at"]
                        else None,
                    }
                )
                for row in rows[:limit]
            ],
            next_cursor=rows[limit - 1]["id"] if len(rows) > limit else None,
        )
