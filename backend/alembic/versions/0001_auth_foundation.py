import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from alembic import op

revision = "0001_auth_foundation"
down_revision = None
branch_labels = None
depends_on = None

_OPTIONS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("email_normalized", sa.String(254, collation="utf8mb4_bin"), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.Enum("USER", "ADMIN"), server_default="USER", nullable=False),
        sa.Column("status", sa.Enum("ACTIVE", "DISABLED"), server_default="ACTIVE", nullable=False),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=6),
            server_default=sa.text("CURRENT_TIMESTAMP(6)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            mysql.DATETIME(fsp=6),
            server_default=sa.text("CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)"),
            nullable=False,
        ),
        sa.Column(
            "password_changed_at",
            mysql.DATETIME(fsp=6),
            server_default=sa.text("CURRENT_TIMESTAMP(6)"),
            nullable=False,
        ),
        sa.UniqueConstraint("email_normalized", name="uq_users_email"),
        sa.Index("ix_users_role_id", "role", "id"),
        sa.Index("ix_users_status_id", "status", "id"),
        **_OPTIONS,
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True),
        sa.Column("user_id", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("token_hash", mysql.BINARY(32), nullable=False),
        sa.Column("csrf_hash", mysql.BINARY(32), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("last_seen_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("revoked_at", mysql.DATETIME(fsp=6)),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_sessions_user", ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("token_hash", name="uq_session_hash"),
        sa.Index("ix_sessions_user", "user_id", "revoked_at", "expires_at"),
        sa.Index("ix_sessions_expiry", "expires_at"),
        **_OPTIONS,
    )
    op.create_table(
        "rate_limit_buckets",
        sa.Column("scope", sa.String(40), primary_key=True),
        sa.Column("subject_hash", mysql.BINARY(32), primary_key=True),
        sa.Column("window_start", mysql.DATETIME(fsp=6), primary_key=True),
        sa.Column("count", mysql.INTEGER(unsigned=True), server_default="0", nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Index("ix_bucket_expiry", "expires_at"),
        **_OPTIONS,
    )
    op.create_table(
        "audit_events",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True),
        sa.Column("actor_user_id", mysql.BIGINT(unsigned=True)),
        sa.Column("actor_kind", sa.Enum("GUEST", "USER", "ADMIN", "CLI"), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("target_type", sa.String(40)),
        sa.Column("target_id", sa.String(64)),
        sa.Column("request_id", sa.String(64)),
        sa.Column("outcome", sa.Enum("SUCCESS", "FAILURE", "DENIED"), nullable=False),
        sa.Column("metadata_json", mysql.JSON),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=6),
            server_default=sa.text("CURRENT_TIMESTAMP(6)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], name="fk_audit_actor", ondelete="RESTRICT"
        ),
        sa.Index("ix_audit_time", "created_at"),
        sa.Index("ix_audit_actor", "actor_user_id", "created_at"),
        sa.Index("ix_audit_type_id", "event_type", "id"),
        **_OPTIONS,
    )


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("rate_limit_buckets")
    op.drop_table("auth_sessions")
    op.drop_table("users")
