from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    String,
    Table,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mysql import BINARY, CHAR, DATETIME, DOUBLE, JSON, SMALLINT, VARCHAR

from app.benchmark.tables import large, metadata, tiny
from app.models import TABLE_OPTIONS

ascii_key = CHAR(64, charset="ascii", collation="ascii_bin")
identifier = CHAR(36, charset="ascii", collation="ascii_bin")
utc = DATETIME(fsp=6)
now = text("CURRENT_TIMESTAMP(6)")
precision = DOUBLE(asdecimal=False)
small = SMALLINT(unsigned=True)


def ascii_text(length: int) -> VARCHAR:
    return VARCHAR(length, charset="ascii", collation="ascii_bin")


generator_caches = Table(
    "generator_caches",
    metadata,
    Column("id", large, primary_key=True),
    Column("cache_key", ascii_key, nullable=False),
    Column("canonical_smiles", ascii_text(1024), nullable=False),
    Column("canonical_sha256", BINARY(32), nullable=False),
    Column("product_smiles", ascii_text(1024)),
    Column("molecular_formula", String(120)),
    Column("generator_version", String(80), nullable=False),
    Column("model_sha256", CHAR(64), nullable=False),
    Column("templates_sha256", CHAR(64), nullable=False),
    Column("search_config", JSON, nullable=False),
    Column("preprocessing_version", String(80), nullable=False),
    Column("rerank_version", String(120)),
    Column("rerank_bundle", String(80)),
    Column("rerank_seed", small),
    Column("baseline_checkpoint_sha256", CHAR(64)),
    Column("augmented_checkpoint_sha256", CHAR(64)),
    Column("status", String(12), nullable=False),
    Column("lease_token", identifier),
    Column("lease_expires_at", utc),
    Column("attempts", tiny, nullable=False, server_default="0"),
    Column("error_code", String(60)),
    Column("candidate_count", tiny),
    Column("candidate_hash", CHAR(64)),
    Column("generator_ms", precision),
    Column("rerank_ms", precision),
    Column("created_at", utc, nullable=False, server_default=now),
    Column(
        "updated_at",
        utc,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)"),
    ),
    Column("completed_at", utc),
    UniqueConstraint("cache_key", name="uq_rr_generator_cache_key"),
    Index("ix_rr_generator_cache_product", "canonical_sha256"),
    Index("ix_rr_generator_cache_status", "status", "completed_at", "id"),
    CheckConstraint(
        "status IN ('RUNNING','COMPLETED','FAILED')", name="ck_rr_generator_cache_state"
    ),
    CheckConstraint(
        "status <> 'COMPLETED' OR (candidate_count IS NOT NULL AND candidate_hash IS NOT NULL "
        "AND completed_at IS NOT NULL AND lease_token IS NULL)",
        name="ck_rr_generator_cache_done",
    ),
    CheckConstraint(
        "candidate_count IS NULL OR candidate_count <= 10", name="ck_rr_generator_cache_count"
    ),
    **TABLE_OPTIONS,
)
generator_candidates = Table(
    "generator_candidates",
    metadata,
    Column(
        "cache_id",
        large,
        ForeignKey("generator_caches.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("generator_rank", tiny, primary_key=True),
    Column("precursor_smiles", ascii_text(4096), nullable=False),
    Column("precursor_count", tiny, nullable=False),
    Column("policy_score", precision, nullable=False),
    Column("baseline_rank", tiny),
    Column("baseline_score", precision),
    Column("augmented_rank", tiny),
    Column("augmented_score", precision),
    CheckConstraint("generator_rank BETWEEN 1 AND 10", name="ck_rr_generator_rank"),
    CheckConstraint("policy_score > 0", name="ck_rr_generator_score"),
    CheckConstraint(
        "baseline_rank IS NULL OR baseline_rank BETWEEN 1 AND 10",
        name="ck_rr_generator_baseline_rank",
    ),
    CheckConstraint(
        "augmented_rank IS NULL OR augmented_rank BETWEEN 1 AND 10",
        name="ck_rr_generator_augmented_rank",
    ),
    **TABLE_OPTIONS,
)
history = Table(
    "prediction_history",
    metadata,
    Column("id", large, primary_key=True),
    Column("user_id", large, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
    Column(
        "cache_id",
        large,
        ForeignKey("generator_caches.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("cache_outcome", String(12), nullable=False),
    Column("input_name", String(200)),
    Column("latency_ms", precision, nullable=False),
    Column("requested_at", utc, nullable=False, server_default=now),
    Index("ix_rr_history_user", "user_id", "requested_at", "id"),
    Index("ix_rr_history_cache", "cache_id"),
    CheckConstraint(
        "cache_outcome IN ('CACHE_HIT','CACHE_MISS')", name="ck_rr_history_outcome"
    ),
    **TABLE_OPTIONS,
)

TABLES = (generator_caches, generator_candidates, history)
