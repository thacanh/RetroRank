from alembic import op

revision = "0004_prediction_cache"
down_revision = "0003_checkpoint_jobs"
branch_labels = None
depends_on = None

DDL = (
    """CREATE TABLE generator_caches (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    cache_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    canonical_smiles VARCHAR(1024) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    canonical_sha256 BINARY(32) NOT NULL, 
    product_smiles VARCHAR(1024) CHARACTER SET ascii COLLATE ascii_bin, 
    molecular_formula VARCHAR(120), 
    generator_version VARCHAR(80) NOT NULL, 
    model_sha256 CHAR(64) NOT NULL, 
    templates_sha256 CHAR(64) NOT NULL, 
    search_config JSON NOT NULL, 
    preprocessing_version VARCHAR(80) NOT NULL, 
    status VARCHAR(12) NOT NULL, 
    lease_token CHAR(36) CHARACTER SET ascii COLLATE ascii_bin, 
    lease_expires_at DATETIME(6), 
    attempts TINYINT UNSIGNED NOT NULL DEFAULT '0', 
    error_code VARCHAR(60), 
    candidate_count TINYINT UNSIGNED, 
    candidate_hash CHAR(64), 
    generator_ms DOUBLE, 
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), 
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), 
    completed_at DATETIME(6), 
    PRIMARY KEY (id), 
    CONSTRAINT uq_rr_generator_cache_key UNIQUE (cache_key), 
    CONSTRAINT ck_rr_generator_cache_state CHECK (status IN ('RUNNING','COMPLETED','FAILED')), 
    CONSTRAINT ck_rr_generator_cache_done CHECK (status <> 'COMPLETED' OR (candidate_count IS NOT NULL AND candidate_hash IS NOT NULL AND completed_at IS NOT NULL AND lease_token IS NULL)), 
    CONSTRAINT ck_rr_generator_cache_count CHECK (candidate_count IS NULL OR candidate_count <= 10)
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE INDEX ix_rr_generator_cache_product ON generator_caches (canonical_sha256)""",
    """CREATE INDEX ix_rr_generator_cache_status ON generator_caches (status, completed_at, id)""",
    """CREATE TABLE generator_candidates (
    cache_id BIGINT UNSIGNED NOT NULL, 
    generator_rank TINYINT UNSIGNED NOT NULL, 
    precursor_smiles VARCHAR(4096) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    precursor_count TINYINT UNSIGNED NOT NULL, 
    policy_score DOUBLE NOT NULL, 
    PRIMARY KEY (cache_id, generator_rank), 
    FOREIGN KEY(cache_id) REFERENCES generator_caches (id) ON DELETE RESTRICT, 
    CONSTRAINT ck_rr_generator_rank CHECK (generator_rank BETWEEN 1 AND 10), 
    CONSTRAINT ck_rr_generator_score CHECK (policy_score > 0)
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE TABLE prediction_history (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    user_id BIGINT UNSIGNED NOT NULL, 
    cache_id BIGINT UNSIGNED NOT NULL, 
    cache_outcome VARCHAR(12) NOT NULL, 
    input_name VARCHAR(200), 
    latency_ms DOUBLE NOT NULL, 
    requested_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT, 
    FOREIGN KEY(cache_id) REFERENCES generator_caches (id) ON DELETE RESTRICT, 
    CONSTRAINT ck_rr_history_outcome CHECK (cache_outcome IN ('CACHE_HIT','CACHE_MISS'))
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE INDEX ix_rr_history_user ON prediction_history (user_id, requested_at, id)""",
    """CREATE INDEX ix_rr_history_cache ON prediction_history (cache_id)""",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.drop_table("prediction_history")
    op.drop_table("generator_candidates")
    op.drop_table("generator_caches")
