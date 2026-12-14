from alembic import op

revision = "0003_checkpoint_jobs"
down_revision = "0002_benchmark_replay"
branch_labels = None
depends_on = None

DDL = (
    """CREATE TABLE model_compatibilities (
    model_id BIGINT UNSIGNED NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    input_dim TINYINT UNSIGNED NOT NULL, 
    checkpoint_sha256 VARCHAR(64) NOT NULL, 
    normalizer_sha256 VARCHAR(64) NOT NULL, 
    cache_sha256 VARCHAR(64) NOT NULL, 
    bundle_hash VARCHAR(64) NOT NULL, 
    checkpoint_artifact_id BIGINT UNSIGNED NOT NULL, 
    cache_artifact_id BIGINT UNSIGNED NOT NULL, 
    evidence JSON NOT NULL, 
    verified_at DATETIME(6) NOT NULL, 
    PRIMARY KEY (model_id), 
    CONSTRAINT ck_rr_model_compatibility CHECK (status IN ('AVAILABLE','INCOMPATIBLE')), 
    FOREIGN KEY(model_id) REFERENCES model_versions (id) ON DELETE RESTRICT, 
    FOREIGN KEY(checkpoint_artifact_id) REFERENCES artifacts (id) ON DELETE RESTRICT, 
    FOREIGN KEY(cache_artifact_id) REFERENCES artifacts (id) ON DELETE RESTRICT
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE TABLE verified_checkpoint_inputs (
    list_id BIGINT UNSIGNED NOT NULL, 
    bundle_hash VARCHAR(64) NOT NULL, 
    candidate_fingerprint VARCHAR(64) NOT NULL, 
    PRIMARY KEY (list_id), 
    FOREIGN KEY(list_id) REFERENCES candidate_lists (id) ON DELETE RESTRICT
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE TABLE worker_instances (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    bundle_hash VARCHAR(64), 
    runtime VARCHAR(80) NOT NULL, 
    started_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), 
    heartbeat_at DATETIME(6) NOT NULL, 
    error_code VARCHAR(60), 
    PRIMARY KEY (id)
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE INDEX ix_rr_worker_heartbeat ON worker_instances (heartbeat_at)""",
    """CREATE TABLE prediction_jobs (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    owner_user_id BIGINT UNSIGNED NOT NULL, 
    benchmark_list_id BIGINT UNSIGNED NOT NULL, 
    mode VARCHAR(20) NOT NULL, 
    request_key VARCHAR(64) NOT NULL, 
    request_hash BINARY(32) NOT NULL, 
    requested_config JSON NOT NULL, 
    status VARCHAR(12) NOT NULL, 
    stage VARCHAR(24), 
    worker_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin, 
    lease_token CHAR(36) CHARACTER SET ascii COLLATE ascii_bin, 
    lease_expires_at DATETIME(6), 
    heartbeat_at DATETIME(6), 
    attempts TINYINT UNSIGNED NOT NULL DEFAULT '0', 
    max_attempts TINYINT UNSIGNED NOT NULL DEFAULT '2', 
    cancel_requested BOOL NOT NULL DEFAULT '0', 
    available_at DATETIME(6) NOT NULL, 
    deadline_at DATETIME(6) NOT NULL, 
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), 
    started_at DATETIME(6), 
    finished_at DATETIME(6), 
    deleted_at DATETIME(6), 
    error_code VARCHAR(60), 
    PRIMARY KEY (id), 
    CONSTRAINT uq_rr_job_key UNIQUE (owner_user_id, request_key), 
    CONSTRAINT uq_rr_job_list_scope UNIQUE (id, benchmark_list_id), 
    CONSTRAINT ck_rr_job_state CHECK (status IN ('QUEUED','RUNNING','SUCCEEDED','FAILED','CANCELLED')), 
    CONSTRAINT ck_rr_job_mode_attempts CHECK (mode = 'checkpoint' AND attempts <= max_attempts), 
    FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE RESTRICT, 
    FOREIGN KEY(benchmark_list_id) REFERENCES verified_checkpoint_inputs (list_id) ON DELETE RESTRICT, 
    FOREIGN KEY(worker_id) REFERENCES worker_instances (id) ON DELETE RESTRICT
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE INDEX ix_rr_job_claim ON prediction_jobs (status, available_at, created_at, id)""",
    """CREATE INDEX ix_rr_job_history ON prediction_jobs (owner_user_id, deleted_at, created_at, id)""",
    """CREATE INDEX ix_rr_job_lease ON prediction_jobs (status, lease_expires_at)""",
    """CREATE TABLE job_model_bindings (
    job_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    model_id BIGINT UNSIGNED NOT NULL, 
    arm VARCHAR(20) NOT NULL, 
    bundle_hash VARCHAR(64) NOT NULL, 
    provenance JSON NOT NULL, 
    PRIMARY KEY (job_id, model_id), 
    CONSTRAINT uq_rr_job_arm UNIQUE (job_id, arm), 
    FOREIGN KEY(job_id) REFERENCES prediction_jobs (id) ON DELETE RESTRICT, 
    FOREIGN KEY(model_id) REFERENCES model_versions (id) ON DELETE RESTRICT
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE TABLE job_attempts (
    job_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    number TINYINT UNSIGNED NOT NULL, 
    worker_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    lease_token CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    started_at DATETIME(6) NOT NULL, 
    finished_at DATETIME(6), 
    outcome VARCHAR(16), 
    error_code VARCHAR(60), 
    PRIMARY KEY (job_id, number), 
    FOREIGN KEY(job_id) REFERENCES prediction_jobs (id) ON DELETE RESTRICT, 
    FOREIGN KEY(worker_id) REFERENCES worker_instances (id) ON DELETE RESTRICT, 
    UNIQUE (lease_token)
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE TABLE job_events (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    job_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    event VARCHAR(30) NOT NULL, 
    attempt TINYINT UNSIGNED NOT NULL, 
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), 
    detail JSON, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id) REFERENCES prediction_jobs (id) ON DELETE RESTRICT
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE INDEX ix_rr_job_events ON job_events (job_id, id)""",
    """CREATE TABLE inference_runs (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    job_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, 
    model_id BIGINT UNSIGNED NOT NULL, 
    benchmark_list_id BIGINT UNSIGNED NOT NULL, 
    attempt_number TINYINT UNSIGNED NOT NULL, 
    reference_rank TINYINT UNSIGNED, 
    frozen_reference_rank TINYINT UNSIGNED, 
    runtime_ms DOUBLE NOT NULL, 
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), 
    timings JSON NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id, model_id) REFERENCES job_model_bindings (job_id, model_id) ON DELETE RESTRICT, 
    FOREIGN KEY(job_id, benchmark_list_id) REFERENCES prediction_jobs (id, benchmark_list_id) ON DELETE RESTRICT, 
    FOREIGN KEY(job_id, attempt_number) REFERENCES job_attempts (job_id, number) ON DELETE RESTRICT, 
    CONSTRAINT uq_rr_inference_run UNIQUE (job_id, model_id), 
    CONSTRAINT uq_rr_inference_list_scope UNIQUE (id, benchmark_list_id)
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE INDEX ix_rr_inference_attempt ON inference_runs (job_id, attempt_number)""",
    """CREATE INDEX ix_rr_inference_job_list ON inference_runs (job_id, benchmark_list_id)""",
    """CREATE TABLE ranking_results (
    run_id BIGINT UNSIGNED NOT NULL, 
    prior_rank TINYINT UNSIGNED NOT NULL, 
    benchmark_list_id BIGINT UNSIGNED NOT NULL, 
    `rank` TINYINT UNSIGNED NOT NULL, 
    score DOUBLE NOT NULL, 
    PRIMARY KEY (run_id, prior_rank), 
    FOREIGN KEY(run_id, benchmark_list_id) REFERENCES inference_runs (id, benchmark_list_id) ON DELETE RESTRICT, 
    FOREIGN KEY(benchmark_list_id, prior_rank) REFERENCES candidates (list_id, prior_rank) ON DELETE RESTRICT, 
    CONSTRAINT uq_rr_rank_run_rank UNIQUE (run_id, `rank`), 
    CONSTRAINT ck_rr_rank_range CHECK (`rank` BETWEEN 1 AND 10)
)CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci""",
    """CREATE INDEX ix_rr_ranking_candidate ON ranking_results (benchmark_list_id, prior_rank)""",
    """CREATE INDEX ix_rr_ranking_run_list ON ranking_results (run_id, benchmark_list_id)""",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.drop_table("ranking_results")
    op.drop_table("inference_runs")
    op.drop_table("job_events")
    op.drop_table("job_attempts")
    op.drop_table("job_model_bindings")
    op.drop_table("prediction_jobs")
    op.drop_table("worker_instances")
    op.drop_table("verified_checkpoint_inputs")
    op.drop_table("model_compatibilities")
