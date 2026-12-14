from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mysql import (
    BIGINT,
    BINARY,
    DATETIME,
    DOUBLE,
    INTEGER,
    JSON,
    SMALLINT,
    TINYINT,
)

from app.models import TABLE_OPTIONS, Base

metadata = Base.metadata
large = BIGINT(unsigned=True)
integer = INTEGER(unsigned=True)
small = SMALLINT(unsigned=True)
tiny = TINYINT(unsigned=True)
precision = DOUBLE(asdecimal=False)
now = text("CURRENT_TIMESTAMP(6)")

releases = Table(
    "dataset_releases",
    metadata,
    Column("id", large, primary_key=True),
    Column("name", String(80), nullable=False),
    Column("version", String(30), nullable=False),
    Column("doi", String(120), nullable=False),
    Column("git_commit", String(40), nullable=False),
    Column("manifest_sha256", String(64), nullable=False),
    Column("status", String(20), nullable=False),
    Column("counts", JSON),
    Column("created_at", DATETIME(fsp=6), nullable=False, server_default=now),
    Column("published_at", DATETIME(fsp=6)),
    UniqueConstraint("name", "version", name="uq_rr_release_version"),
    CheckConstraint("status IN ('DISCOVERED','PUBLISHED')", name="ck_rr_release_state"),
    **TABLE_OPTIONS,
)
artifacts = Table(
    "artifacts",
    metadata,
    Column("id", large, primary_key=True),
    Column(
        "release_id", large, ForeignKey("dataset_releases.id", ondelete="RESTRICT"), nullable=False
    ),
    Column("code", String(40), nullable=False),
    Column("category", String(32), nullable=False),
    Column("filename", String(128), nullable=False),
    Column("source_url", String(500), nullable=False),
    Column("size_bytes", large, nullable=False),
    Column("checksum_algorithm", String(12), nullable=False),
    Column("expected_checksum", String(64), nullable=False),
    Column("observed_checksum", String(64)),
    Column("storage_key", String(220)),
    Column("license", String(350), nullable=False),
    Column("verification_status", String(24), nullable=False),
    Column("import_status", String(24), nullable=False),
    Column("created_at", DATETIME(fsp=6), nullable=False, server_default=now),
    Column("verified_at", DATETIME(fsp=6)),
    Column("error_code", String(70)),
    UniqueConstraint("release_id", "code", name="uq_rr_artifact_code"),
    UniqueConstraint("release_id", "filename", name="uq_rr_artifact_file"),
    UniqueConstraint("release_id", "id", name="uq_rr_artifact_scope"),
    **TABLE_OPTIONS,
)
import_runs = Table(
    "artifact_import_runs",
    metadata,
    Column("id", large, primary_key=True),
    Column(
        "release_id", large, ForeignKey("dataset_releases.id", ondelete="RESTRICT"), nullable=False
    ),
    Column("operation", String(20), nullable=False),
    Column("status", String(24), nullable=False),
    Column("started_at", DATETIME(fsp=6), nullable=False, server_default=now),
    Column("finished_at", DATETIME(fsp=6)),
    Column("counts", JSON),
    Column("duration_ms", integer),
    Column("error_code", String(70)),
    Index("ix_rr_import_release_id", "release_id", "id"),
    **TABLE_OPTIONS,
)
molecules = Table(
    "molecules",
    metadata,
    Column("id", large, primary_key=True),
    Column("canonical_sha256", BINARY(32), nullable=False, unique=True),
    Column("canonical_smiles", Text(collation="utf8mb4_bin"), nullable=False),
    **TABLE_OPTIONS,
)
precursors = Table(
    "precursor_sets",
    metadata,
    Column("id", large, primary_key=True),
    Column("identity_sha256", BINARY(32), nullable=False, unique=True),
    Column("canonical_identity", Text(collation="utf8mb4_bin"), nullable=False),
    **TABLE_OPTIONS,
)


def scoped_table(name: str, *items: Column | object) -> Table:
    return Table(
        name,
        metadata,
        Column("id", large, primary_key=True),
        Column(
            "release_id",
            large,
            ForeignKey("dataset_releases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        *items,  # type: ignore[arg-type]
        UniqueConstraint("release_id", "id", name=f"uq_rr_{name}_scope"),
        **TABLE_OPTIONS,
    )


reactions = scoped_table(
    "reactions",
    Column("source_reaction_id", integer, nullable=False),
    Column("split", String(16), nullable=False),
    Column("reaction_class", String(30)),
    Column("product_id", large, ForeignKey("molecules.id", ondelete="RESTRICT"), nullable=False),
    Column(
        "reference_set_id",
        large,
        ForeignKey("precursor_sets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("product_smiles", Text, nullable=False),
    Column("reference_smiles", Text, nullable=False),
    UniqueConstraint("release_id", "source_reaction_id", name="uq_rr_source_reaction"),
    Index("ix_rr_reaction_product", "release_id", "product_id"),
)
pools = scoped_table(
    "pool_versions",
    Column("code", String(30), nullable=False),
    Column("source_code", String(45), nullable=False),
    Column("label", String(100), nullable=False),
    Column("prior_semantics", String(250), nullable=False),
    Column("candidate_cap", tiny, nullable=False),
    UniqueConstraint("release_id", "code", name="uq_rr_pool_code"),
)
protocols = scoped_table(
    "protocols",
    Column("code", String(35), nullable=False),
    Column("label", String(130), nullable=False),
    Column("kind", String(25), nullable=False),
    Column("source_codes", JSON, nullable=False),
    Column("seeds", JSON, nullable=False),
    UniqueConstraint("release_id", "code", name="uq_rr_protocol_code"),
)
cohorts = scoped_table(
    "cohorts",
    Column("code", String(30), nullable=False),
    Column("label", String(130), nullable=False),
    Column("definition", String(350), nullable=False),
    Column("reactions", integer),
    UniqueConstraint("release_id", "code", name="uq_rr_cohort_code"),
)
lists = scoped_table(
    "candidate_lists",
    Column("reaction_id", large, nullable=False),
    Column("pool_id", large, nullable=False),
    Column("candidate_count", tiny, nullable=False),
    Column("covered", Boolean),
    Column("status", String(20), nullable=False),
    ForeignKeyConstraint(
        ["release_id", "reaction_id"], ["reactions.release_id", "reactions.id"], ondelete="RESTRICT"
    ),
    ForeignKeyConstraint(
        ["release_id", "pool_id"],
        ["pool_versions.release_id", "pool_versions.id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("release_id", "reaction_id", "pool_id", name="uq_rr_reaction_pool"),
    Index("ix_rr_pool_coverage", "release_id", "pool_id", "covered", "reaction_id"),
    CheckConstraint("candidate_count <= 10", name="ck_rr_list_cap"),
)
candidates = Table(
    "candidates",
    metadata,
    Column(
        "list_id", large, ForeignKey("candidate_lists.id", ondelete="RESTRICT"), primary_key=True
    ),
    Column("prior_rank", tiny, primary_key=True),
    Column(
        "precursor_id", large, ForeignKey("precursor_sets.id", ondelete="RESTRICT"), nullable=False
    ),
    Column("reactants_smiles", Text, nullable=False),
    Column("prior", precision, nullable=False),
    Column("source_aizynthfinder", Boolean),
    Column("source_localretro", Boolean),
    UniqueConstraint("list_id", "precursor_id", name="uq_rr_list_candidate"),
    CheckConstraint("prior_rank BETWEEN 1 AND 10", name="ck_rr_prior_rank"),
    **TABLE_OPTIONS,
)
ranks = Table(
    "benchmark_reference_ranks",
    metadata,
    Column("release_id", large, nullable=False),
    Column("list_id", large, primary_key=True),
    Column("protocol_id", large, primary_key=True),
    Column("seed", small, primary_key=True),
    Column("prior_rank", tiny, nullable=False),
    Column("baseline_rank", tiny, nullable=False),
    Column("augmented_rank", tiny, nullable=False),
    ForeignKeyConstraint(
        ["release_id", "list_id"],
        ["candidate_lists.release_id", "candidate_lists.id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["release_id", "protocol_id"], ["protocols.release_id", "protocols.id"], ondelete="RESTRICT"
    ),
    CheckConstraint(
        "prior_rank BETWEEN 1 AND 10 AND baseline_rank BETWEEN 1 AND 10 AND augmented_rank BETWEEN 1 AND 10",
        name="ck_rr_reference_ranks",
    ),
    Index("release_id_2", "release_id", "protocol_id"),
    **TABLE_OPTIONS,
)
models = scoped_table(
    "model_versions",
    Column("protocol_id", large, nullable=False),
    Column("pool_id", large, nullable=False),
    Column("arm", String(20), nullable=False),
    Column("seed", small, nullable=False),
    Column("source_protocol", String(100), nullable=False),
    Column("source_member", String(350), nullable=False),
    ForeignKeyConstraint(
        ["release_id", "protocol_id"], ["protocols.release_id", "protocols.id"], ondelete="RESTRICT"
    ),
    ForeignKeyConstraint(
        ["release_id", "pool_id"],
        ["pool_versions.release_id", "pool_versions.id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint(
        "release_id", "protocol_id", "pool_id", "arm", "seed", name="uq_rr_model_metadata"
    ),
)
metrics = scoped_table(
    "benchmark_metrics",
    Column("pool_id", large, nullable=False),
    Column("comparison_pool_id", large),
    Column("protocol_id", large, nullable=False),
    Column("cohort_id", large, nullable=False),
    Column("artifact_id", large, nullable=False),
    Column("key_hash", BINARY(32), nullable=False),
    Column("seed", small, nullable=False),
    Column("n_seeds", small, nullable=False),
    Column("n_reactions", integer, nullable=False),
    Column("kind", String(25), nullable=False),
    Column("metric", String(20), nullable=False),
    Column("arm", String(25), nullable=False),
    Column("unit", String(25), nullable=False),
    Column("estimate", precision, nullable=False),
    Column("ci_low", precision),
    Column("ci_high", precision),
    Column("ci_method", String(45)),
    Column("source_kind", String(25), nullable=False),
    Column("source_member", String(350), nullable=False),
    Column("source_locator", String(250), nullable=False),
    ForeignKeyConstraint(
        ["release_id", "protocol_id"], ["protocols.release_id", "protocols.id"], ondelete="RESTRICT"
    ),
    ForeignKeyConstraint(
        ["release_id", "pool_id"],
        ["pool_versions.release_id", "pool_versions.id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["release_id", "comparison_pool_id"],
        ["pool_versions.release_id", "pool_versions.id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["release_id", "cohort_id"], ["cohorts.release_id", "cohorts.id"], ondelete="RESTRICT"
    ),
    ForeignKeyConstraint(
        ["release_id", "artifact_id"], ["artifacts.release_id", "artifacts.id"], ondelete="RESTRICT"
    ),
    UniqueConstraint("release_id", "key_hash", name="uq_rr_metric_key"),
    Index("ix_rr_metric_filters", "release_id", "protocol_id", "cohort_id", "seed", "kind"),
    Index("release_id_2", "release_id", "pool_id"),
    Index("release_id_3", "release_id", "comparison_pool_id"),
    Index("release_id_4", "release_id", "cohort_id"),
    Index("release_id_5", "release_id", "artifact_id"),
)
