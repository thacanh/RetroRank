from alembic import op

revision = "0005_live_rerank"
down_revision = "0004_prediction_cache"
branch_labels = None
depends_on = None

UPGRADE_DDL = (
    """ALTER TABLE generator_caches
    ADD COLUMN rerank_version VARCHAR(120) AFTER preprocessing_version,
    ADD COLUMN rerank_bundle VARCHAR(80) AFTER rerank_version,
    ADD COLUMN rerank_seed SMALLINT UNSIGNED AFTER rerank_bundle,
    ADD COLUMN baseline_checkpoint_sha256 CHAR(64) AFTER rerank_seed,
    ADD COLUMN augmented_checkpoint_sha256 CHAR(64) AFTER baseline_checkpoint_sha256,
    ADD COLUMN rerank_ms DOUBLE AFTER generator_ms""",
    """ALTER TABLE generator_candidates
    ADD COLUMN baseline_rank TINYINT UNSIGNED AFTER policy_score,
    ADD COLUMN baseline_score DOUBLE AFTER baseline_rank,
    ADD COLUMN augmented_rank TINYINT UNSIGNED AFTER baseline_score,
    ADD COLUMN augmented_score DOUBLE AFTER augmented_rank,
    ADD CONSTRAINT ck_rr_generator_baseline_rank CHECK (baseline_rank IS NULL OR baseline_rank BETWEEN 1 AND 10),
    ADD CONSTRAINT ck_rr_generator_augmented_rank CHECK (augmented_rank IS NULL OR augmented_rank BETWEEN 1 AND 10)""",
)

DOWNGRADE_DDL = (
    """ALTER TABLE generator_candidates
    DROP CHECK ck_rr_generator_augmented_rank,
    DROP CHECK ck_rr_generator_baseline_rank,
    DROP COLUMN augmented_score,
    DROP COLUMN augmented_rank,
    DROP COLUMN baseline_score,
    DROP COLUMN baseline_rank""",
    """ALTER TABLE generator_caches
    DROP COLUMN rerank_ms,
    DROP COLUMN augmented_checkpoint_sha256,
    DROP COLUMN baseline_checkpoint_sha256,
    DROP COLUMN rerank_seed,
    DROP COLUMN rerank_bundle,
    DROP COLUMN rerank_version""",
)


def upgrade() -> None:
    for statement in UPGRADE_DDL:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_DDL:
        op.execute(statement)
