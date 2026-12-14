from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Table,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mysql import BINARY, CHAR, DATETIME, DOUBLE, JSON

from app.benchmark.tables import large, metadata, tiny
from app.models import TABLE_OPTIONS

identifier = CHAR(36, charset="ascii", collation="ascii_bin")
utc = DATETIME(fsp=6)
now = text("CURRENT_TIMESTAMP(6)")

compatibilities = Table(
    "model_compatibilities",
    metadata,
    Column(
        "model_id", large, ForeignKey("model_versions.id", ondelete="RESTRICT"), primary_key=True
    ),
    Column("status", String(20), nullable=False),
    Column("input_dim", tiny, nullable=False),
    Column("checkpoint_sha256", String(64), nullable=False),
    Column("normalizer_sha256", String(64), nullable=False),
    Column("cache_sha256", String(64), nullable=False),
    Column("bundle_hash", String(64), nullable=False),
    Column(
        "checkpoint_artifact_id",
        large,
        ForeignKey("artifacts.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "cache_artifact_id", large, ForeignKey("artifacts.id", ondelete="RESTRICT"), nullable=False
    ),
    Column("evidence", JSON, nullable=False),
    Column("verified_at", utc, nullable=False),
    CheckConstraint("status IN ('AVAILABLE','INCOMPATIBLE')", name="ck_rr_model_compatibility"),
    **TABLE_OPTIONS,
)
inputs = Table(
    "verified_checkpoint_inputs",
    metadata,
    Column(
        "list_id", large, ForeignKey("candidate_lists.id", ondelete="RESTRICT"), primary_key=True
    ),
    Column("bundle_hash", String(64), nullable=False),
    Column("candidate_fingerprint", String(64), nullable=False),
    **TABLE_OPTIONS,
)
workers = Table(
    "worker_instances",
    metadata,
    Column("id", identifier, primary_key=True),
    Column("status", String(20), nullable=False),
    Column("bundle_hash", String(64)),
    Column("runtime", String(80), nullable=False),
    Column("started_at", utc, nullable=False, server_default=now),
    Column("heartbeat_at", utc, nullable=False),
    Column("error_code", String(60)),
    Index("ix_rr_worker_heartbeat", "heartbeat_at"),
    **TABLE_OPTIONS,
)
jobs = Table(
    "prediction_jobs",
    metadata,
    Column("id", identifier, primary_key=True),
    Column("owner_user_id", large, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
    Column(
        "benchmark_list_id",
        large,
        ForeignKey("verified_checkpoint_inputs.list_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("mode", String(20), nullable=False),
    Column("request_key", String(64), nullable=False),
    Column("request_hash", BINARY(32), nullable=False),
    Column("requested_config", JSON, nullable=False),
    Column("status", String(12), nullable=False),
    Column("stage", String(24)),
    Column("worker_id", identifier, ForeignKey("worker_instances.id", ondelete="RESTRICT")),
    Column("lease_token", identifier),
    Column("lease_expires_at", utc),
    Column("heartbeat_at", utc),
    Column("attempts", tiny, nullable=False, server_default="0"),
    Column("max_attempts", tiny, nullable=False, server_default="2"),
    Column("cancel_requested", Boolean, nullable=False, server_default="0"),
    Column("available_at", utc, nullable=False),
    Column("deadline_at", utc, nullable=False),
    Column("created_at", utc, nullable=False, server_default=now),
    Column("started_at", utc),
    Column("finished_at", utc),
    Column("deleted_at", utc),
    Column("error_code", String(60)),
    UniqueConstraint("owner_user_id", "request_key", name="uq_rr_job_key"),
    UniqueConstraint("id", "benchmark_list_id", name="uq_rr_job_list_scope"),
    Index("ix_rr_job_claim", "status", "available_at", "created_at", "id"),
    Index("ix_rr_job_lease", "status", "lease_expires_at"),
    Index("ix_rr_job_history", "owner_user_id", "deleted_at", "created_at", "id"),
    CheckConstraint(
        "status IN ('QUEUED','RUNNING','SUCCEEDED','FAILED','CANCELLED')", name="ck_rr_job_state"
    ),
    CheckConstraint(
        "mode = 'checkpoint' AND attempts <= max_attempts", name="ck_rr_job_mode_attempts"
    ),
    **TABLE_OPTIONS,
)
bindings = Table(
    "job_model_bindings",
    metadata,
    Column(
        "job_id",
        identifier,
        ForeignKey("prediction_jobs.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "model_id", large, ForeignKey("model_versions.id", ondelete="RESTRICT"), primary_key=True
    ),
    Column("arm", String(20), nullable=False),
    Column("bundle_hash", String(64), nullable=False),
    Column("provenance", JSON, nullable=False),
    UniqueConstraint("job_id", "arm", name="uq_rr_job_arm"),
    **TABLE_OPTIONS,
)
attempts = Table(
    "job_attempts",
    metadata,
    Column(
        "job_id",
        identifier,
        ForeignKey("prediction_jobs.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("number", tiny, primary_key=True),
    Column(
        "worker_id",
        identifier,
        ForeignKey("worker_instances.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("lease_token", identifier, nullable=False, unique=True),
    Column("started_at", utc, nullable=False),
    Column("finished_at", utc),
    Column("outcome", String(16)),
    Column("error_code", String(60)),
    **TABLE_OPTIONS,
)
events = Table(
    "job_events",
    metadata,
    Column("id", large, primary_key=True),
    Column(
        "job_id", identifier, ForeignKey("prediction_jobs.id", ondelete="RESTRICT"), nullable=False
    ),
    Column("event", String(30), nullable=False),
    Column("attempt", tiny, nullable=False),
    Column("created_at", utc, nullable=False, server_default=now),
    Column("detail", JSON),
    Index("ix_rr_job_events", "job_id", "id"),
    **TABLE_OPTIONS,
)
runs = Table(
    "inference_runs",
    metadata,
    Column("id", large, primary_key=True),
    Column("job_id", identifier, nullable=False),
    Column("model_id", large, nullable=False),
    Column("benchmark_list_id", large, nullable=False),
    Column("attempt_number", tiny, nullable=False),
    Column("reference_rank", tiny),
    Column("frozen_reference_rank", tiny),
    Column("runtime_ms", DOUBLE(asdecimal=False), nullable=False),
    Column("created_at", utc, nullable=False, server_default=now),
    Column("timings", JSON, nullable=False),
    ForeignKeyConstraint(
        ["job_id", "model_id"],
        ["job_model_bindings.job_id", "job_model_bindings.model_id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["job_id", "benchmark_list_id"],
        ["prediction_jobs.id", "prediction_jobs.benchmark_list_id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["job_id", "attempt_number"],
        ["job_attempts.job_id", "job_attempts.number"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("job_id", "model_id", name="uq_rr_inference_run"),
    UniqueConstraint("id", "benchmark_list_id", name="uq_rr_inference_list_scope"),
    Index("ix_rr_inference_job_list", "job_id", "benchmark_list_id"),
    Index("ix_rr_inference_attempt", "job_id", "attempt_number"),
    **TABLE_OPTIONS,
)
rankings = Table(
    "ranking_results",
    metadata,
    Column("run_id", large, primary_key=True),
    Column("prior_rank", tiny, primary_key=True),
    Column("benchmark_list_id", large, nullable=False),
    Column("rank", tiny, nullable=False),
    Column("score", DOUBLE(asdecimal=False), nullable=False),
    ForeignKeyConstraint(
        ["run_id", "benchmark_list_id"],
        ["inference_runs.id", "inference_runs.benchmark_list_id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["benchmark_list_id", "prior_rank"],
        ["candidates.list_id", "candidates.prior_rank"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("run_id", "rank", name="uq_rr_rank_run_rank"),
    Index("ix_rr_ranking_candidate", "benchmark_list_id", "prior_rank"),
    Index("ix_rr_ranking_run_list", "run_id", "benchmark_list_id"),
    CheckConstraint("`rank` BETWEEN 1 AND 10", name="ck_rr_rank_range"),
    **TABLE_OPTIONS,
)

TABLES = (compatibilities, inputs, workers, jobs, bindings, attempts, events, runs, rankings)
