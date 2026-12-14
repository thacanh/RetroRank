from alembic import op

revision = "0002_benchmark_replay"
down_revision = "0001_auth_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE dataset_releases (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	name VARCHAR(80) NOT NULL, 
    	version VARCHAR(30) NOT NULL, 
    	doi VARCHAR(120) NOT NULL, 
    	git_commit VARCHAR(40) NOT NULL, 
    	manifest_sha256 VARCHAR(64) NOT NULL, 
    	status VARCHAR(20) NOT NULL, 
    	counts JSON, 
    	created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), 
    	published_at DATETIME(6), 
    	PRIMARY KEY (id), 
    	CONSTRAINT uq_rr_release_version UNIQUE (name, version), 
    	CONSTRAINT ck_rr_release_state CHECK (status IN ('DISCOVERED','PUBLISHED'))
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE TABLE molecules (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	canonical_sha256 BINARY(32) NOT NULL, 
    	canonical_smiles TEXT COLLATE utf8mb4_bin NOT NULL, 
    	PRIMARY KEY (id), 
    	UNIQUE (canonical_sha256)
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE TABLE precursor_sets (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	identity_sha256 BINARY(32) NOT NULL, 
    	canonical_identity TEXT COLLATE utf8mb4_bin NOT NULL, 
    	PRIMARY KEY (id), 
    	UNIQUE (identity_sha256)
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE TABLE artifact_import_runs (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	release_id BIGINT UNSIGNED NOT NULL, 
    	operation VARCHAR(20) NOT NULL, 
    	status VARCHAR(24) NOT NULL, 
    	started_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), 
    	finished_at DATETIME(6), 
    	counts JSON, 
    	duration_ms INTEGER UNSIGNED, 
    	error_code VARCHAR(70), 
    	PRIMARY KEY (id), 
    	FOREIGN KEY(release_id) REFERENCES dataset_releases (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE INDEX ix_rr_import_release_id ON artifact_import_runs (release_id, id)
    """)
    op.execute("""
    CREATE TABLE artifacts (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	release_id BIGINT UNSIGNED NOT NULL, 
    	code VARCHAR(40) NOT NULL, 
    	category VARCHAR(32) NOT NULL, 
    	filename VARCHAR(128) NOT NULL, 
    	source_url VARCHAR(500) NOT NULL, 
    	size_bytes BIGINT UNSIGNED NOT NULL, 
    	checksum_algorithm VARCHAR(12) NOT NULL, 
    	expected_checksum VARCHAR(64) NOT NULL, 
    	observed_checksum VARCHAR(64), 
    	storage_key VARCHAR(220), 
    	license VARCHAR(350) NOT NULL, 
    	verification_status VARCHAR(24) NOT NULL, 
    	import_status VARCHAR(24) NOT NULL, 
    	created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), 
    	verified_at DATETIME(6), 
    	error_code VARCHAR(70), 
    	PRIMARY KEY (id), 
    	CONSTRAINT uq_rr_artifact_code UNIQUE (release_id, code), 
    	CONSTRAINT uq_rr_artifact_file UNIQUE (release_id, filename), 
    	CONSTRAINT uq_rr_artifact_scope UNIQUE (release_id, id), 
    	FOREIGN KEY(release_id) REFERENCES dataset_releases (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE TABLE cohorts (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	release_id BIGINT UNSIGNED NOT NULL, 
    	code VARCHAR(30) NOT NULL, 
    	label VARCHAR(130) NOT NULL, 
    	definition VARCHAR(350) NOT NULL, 
    	reactions INTEGER UNSIGNED, 
    	PRIMARY KEY (id), 
    	CONSTRAINT uq_rr_cohort_code UNIQUE (release_id, code), 
    	CONSTRAINT uq_rr_cohorts_scope UNIQUE (release_id, id), 
    	FOREIGN KEY(release_id) REFERENCES dataset_releases (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE TABLE pool_versions (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	release_id BIGINT UNSIGNED NOT NULL, 
    	code VARCHAR(30) NOT NULL, 
    	source_code VARCHAR(45) NOT NULL, 
    	label VARCHAR(100) NOT NULL, 
    	prior_semantics VARCHAR(250) NOT NULL, 
    	candidate_cap TINYINT UNSIGNED NOT NULL, 
    	PRIMARY KEY (id), 
    	CONSTRAINT uq_rr_pool_code UNIQUE (release_id, code), 
    	CONSTRAINT uq_rr_pool_versions_scope UNIQUE (release_id, id), 
    	FOREIGN KEY(release_id) REFERENCES dataset_releases (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE TABLE protocols (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	release_id BIGINT UNSIGNED NOT NULL, 
    	code VARCHAR(35) NOT NULL, 
    	label VARCHAR(130) NOT NULL, 
    	kind VARCHAR(25) NOT NULL, 
    	source_codes JSON NOT NULL, 
    	seeds JSON NOT NULL, 
    	PRIMARY KEY (id), 
    	CONSTRAINT uq_rr_protocol_code UNIQUE (release_id, code), 
    	CONSTRAINT uq_rr_protocols_scope UNIQUE (release_id, id), 
    	FOREIGN KEY(release_id) REFERENCES dataset_releases (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE TABLE reactions (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	release_id BIGINT UNSIGNED NOT NULL, 
    	source_reaction_id INTEGER UNSIGNED NOT NULL, 
    	split VARCHAR(16) NOT NULL, 
    	reaction_class VARCHAR(30), 
    	product_id BIGINT UNSIGNED NOT NULL, 
    	reference_set_id BIGINT UNSIGNED NOT NULL, 
    	product_smiles TEXT NOT NULL, 
    	reference_smiles TEXT NOT NULL, 
    	PRIMARY KEY (id), 
    	CONSTRAINT uq_rr_source_reaction UNIQUE (release_id, source_reaction_id), 
    	CONSTRAINT uq_rr_reactions_scope UNIQUE (release_id, id), 
    	FOREIGN KEY(release_id) REFERENCES dataset_releases (id) ON DELETE RESTRICT, 
    	FOREIGN KEY(product_id) REFERENCES molecules (id) ON DELETE RESTRICT, 
    	FOREIGN KEY(reference_set_id) REFERENCES precursor_sets (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE INDEX ix_rr_reaction_product ON reactions (release_id, product_id)
    """)
    op.execute("""
    CREATE TABLE benchmark_metrics (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	release_id BIGINT UNSIGNED NOT NULL, 
    	pool_id BIGINT UNSIGNED NOT NULL, 
    	comparison_pool_id BIGINT UNSIGNED, 
    	protocol_id BIGINT UNSIGNED NOT NULL, 
    	cohort_id BIGINT UNSIGNED NOT NULL, 
    	artifact_id BIGINT UNSIGNED NOT NULL, 
    	key_hash BINARY(32) NOT NULL, 
    	seed SMALLINT UNSIGNED NOT NULL, 
    	n_seeds SMALLINT UNSIGNED NOT NULL, 
    	n_reactions INTEGER UNSIGNED NOT NULL, 
    	kind VARCHAR(25) NOT NULL, 
    	metric VARCHAR(20) NOT NULL, 
    	arm VARCHAR(25) NOT NULL, 
    	unit VARCHAR(25) NOT NULL, 
    	estimate DOUBLE NOT NULL, 
    	ci_low DOUBLE, 
    	ci_high DOUBLE, 
    	ci_method VARCHAR(45), 
    	source_kind VARCHAR(25) NOT NULL, 
    	source_member VARCHAR(350) NOT NULL, 
    	source_locator VARCHAR(250) NOT NULL, 
    	PRIMARY KEY (id), 
    	FOREIGN KEY(release_id, protocol_id) REFERENCES protocols (release_id, id) ON DELETE RESTRICT, 
    	FOREIGN KEY(release_id, pool_id) REFERENCES pool_versions (release_id, id) ON DELETE RESTRICT, 
    	FOREIGN KEY(release_id, comparison_pool_id) REFERENCES pool_versions (release_id, id) ON DELETE RESTRICT, 
    	FOREIGN KEY(release_id, cohort_id) REFERENCES cohorts (release_id, id) ON DELETE RESTRICT, 
    	FOREIGN KEY(release_id, artifact_id) REFERENCES artifacts (release_id, id) ON DELETE RESTRICT, 
    	CONSTRAINT uq_rr_metric_key UNIQUE (release_id, key_hash), 
    	CONSTRAINT uq_rr_benchmark_metrics_scope UNIQUE (release_id, id), 
    	FOREIGN KEY(release_id) REFERENCES dataset_releases (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE INDEX ix_rr_metric_filters ON benchmark_metrics (release_id, protocol_id, cohort_id, seed, kind)
    """)
    op.execute("""
    CREATE TABLE candidate_lists (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	release_id BIGINT UNSIGNED NOT NULL, 
    	reaction_id BIGINT UNSIGNED NOT NULL, 
    	pool_id BIGINT UNSIGNED NOT NULL, 
    	candidate_count TINYINT UNSIGNED NOT NULL, 
    	covered BOOL, 
    	status VARCHAR(20) NOT NULL, 
    	PRIMARY KEY (id), 
    	FOREIGN KEY(release_id, reaction_id) REFERENCES reactions (release_id, id) ON DELETE RESTRICT, 
    	FOREIGN KEY(release_id, pool_id) REFERENCES pool_versions (release_id, id) ON DELETE RESTRICT, 
    	CONSTRAINT uq_rr_reaction_pool UNIQUE (release_id, reaction_id, pool_id), 
    	CONSTRAINT ck_rr_list_cap CHECK (candidate_count <= 10), 
    	CONSTRAINT uq_rr_candidate_lists_scope UNIQUE (release_id, id), 
    	FOREIGN KEY(release_id) REFERENCES dataset_releases (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE INDEX ix_rr_pool_coverage ON candidate_lists (release_id, pool_id, covered, reaction_id)
    """)
    op.execute("""
    CREATE TABLE model_versions (
    	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
    	release_id BIGINT UNSIGNED NOT NULL, 
    	protocol_id BIGINT UNSIGNED NOT NULL, 
    	pool_id BIGINT UNSIGNED NOT NULL, 
    	arm VARCHAR(20) NOT NULL, 
    	seed SMALLINT UNSIGNED NOT NULL, 
    	source_protocol VARCHAR(100) NOT NULL, 
    	source_member VARCHAR(350) NOT NULL, 
    	PRIMARY KEY (id), 
    	FOREIGN KEY(release_id, protocol_id) REFERENCES protocols (release_id, id) ON DELETE RESTRICT, 
    	FOREIGN KEY(release_id, pool_id) REFERENCES pool_versions (release_id, id) ON DELETE RESTRICT, 
    	CONSTRAINT uq_rr_model_metadata UNIQUE (release_id, protocol_id, pool_id, arm, seed), 
    	CONSTRAINT uq_rr_model_versions_scope UNIQUE (release_id, id), 
    	FOREIGN KEY(release_id) REFERENCES dataset_releases (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE TABLE benchmark_reference_ranks (
    	release_id BIGINT UNSIGNED NOT NULL, 
    	list_id BIGINT UNSIGNED NOT NULL, 
    	protocol_id BIGINT UNSIGNED NOT NULL, 
    	seed SMALLINT UNSIGNED NOT NULL, 
    	prior_rank TINYINT UNSIGNED NOT NULL, 
    	baseline_rank TINYINT UNSIGNED NOT NULL, 
    	augmented_rank TINYINT UNSIGNED NOT NULL, 
    	PRIMARY KEY (list_id, protocol_id, seed), 
    	FOREIGN KEY(release_id, list_id) REFERENCES candidate_lists (release_id, id) ON DELETE RESTRICT, 
    	FOREIGN KEY(release_id, protocol_id) REFERENCES protocols (release_id, id) ON DELETE RESTRICT, 
    	CONSTRAINT ck_rr_reference_ranks CHECK (prior_rank BETWEEN 1 AND 10 AND baseline_rank BETWEEN 1 AND 10 AND augmented_rank BETWEEN 1 AND 10)
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)
    op.execute("""
    CREATE TABLE candidates (
    	list_id BIGINT UNSIGNED NOT NULL, 
    	prior_rank TINYINT UNSIGNED NOT NULL, 
    	precursor_id BIGINT UNSIGNED NOT NULL, 
    	reactants_smiles TEXT NOT NULL, 
    	prior DOUBLE NOT NULL, 
    	source_aizynthfinder BOOL, 
    	source_localretro BOOL, 
    	PRIMARY KEY (list_id, prior_rank), 
    	CONSTRAINT uq_rr_list_candidate UNIQUE (list_id, precursor_id), 
    	CONSTRAINT ck_rr_prior_rank CHECK (prior_rank BETWEEN 1 AND 10), 
    	FOREIGN KEY(list_id) REFERENCES candidate_lists (id) ON DELETE RESTRICT, 
    	FOREIGN KEY(precursor_id) REFERENCES precursor_sets (id) ON DELETE RESTRICT
    )CHARSET=utf8mb4 ENGINE=InnoDB COLLATE utf8mb4_0900_ai_ci
    """)


def downgrade() -> None:
    op.drop_table("candidates")
    op.drop_table("benchmark_reference_ranks")
    op.drop_table("model_versions")
    op.drop_table("candidate_lists")
    op.drop_table("benchmark_metrics")
    op.drop_table("reactions")
    op.drop_table("protocols")
    op.drop_table("pool_versions")
    op.drop_table("cohorts")
    op.drop_table("artifacts")
    op.drop_table("artifact_import_runs")
    op.drop_table("precursor_sets")
    op.drop_table("molecules")
    op.drop_table("dataset_releases")
