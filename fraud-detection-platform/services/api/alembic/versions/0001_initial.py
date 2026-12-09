"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2024-01-01 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "merchants",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("name", sa.VARCHAR(255), nullable=False),
        sa.Column("email", sa.VARCHAR(255), nullable=False),
        sa.Column("status", sa.Enum("active", "suspended", "pending"), nullable=False, server_default="pending"),
        sa.Column("webhook_url", sa.VARCHAR(512), nullable=True),
        sa.Column("settings", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_merchant_email"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "users",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("email", sa.VARCHAR(255), nullable=False),
        sa.Column("password_hash", sa.VARCHAR(255), nullable=False),
        sa.Column("full_name", sa.VARCHAR(255), nullable=False),
        sa.Column("role", sa.Enum("merchant", "analyst", "admin", "ml_engineer"), nullable=False),
        sa.Column("merchant_id", sa.CHAR(36), nullable=True),
        sa.Column("is_active", mysql.TINYINT(1), nullable=False, server_default="1"),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["merchant_id"], ["merchants.id"], name="fk_user_merchant", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_user_email"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "api_keys",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("merchant_id", sa.CHAR(36), nullable=False),
        sa.Column("key_prefix", sa.VARCHAR(12), nullable=False),
        sa.Column("key_hash", sa.CHAR(64), nullable=False),
        sa.Column("name", sa.VARCHAR(255), nullable=False),
        sa.Column("is_active", mysql.TINYINT(1), nullable=False, server_default="1"),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["merchant_id"], ["merchants.id"], name="fk_apikey_merchant", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key_hash", name="uq_key_hash"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("user_id", sa.CHAR(36), nullable=False),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked", mysql.TINYINT(1), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_rt_user", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_token_hash"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "transactions",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("merchant_id", sa.CHAR(36), nullable=False),
        sa.Column("idempotency_key", sa.VARCHAR(128), nullable=False),
        sa.Column("user_ref", sa.VARCHAR(255), nullable=False),
        sa.Column("amount", sa.DECIMAL(18, 4), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False, server_default="USD"),
        sa.Column("country", sa.CHAR(2), nullable=False),
        sa.Column("payment_method", sa.Enum("card", "bank_transfer", "wallet", "crypto"), nullable=False),
        sa.Column("card_bin", sa.CHAR(6), nullable=True),
        sa.Column("card_last4", sa.CHAR(4), nullable=True),
        sa.Column("card_country", sa.CHAR(2), nullable=True),
        sa.Column("ip_address", sa.VARCHAR(45), nullable=True),
        sa.Column("device_id", sa.VARCHAR(255), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=True),
        sa.Column("status", sa.Enum("pending", "approved", "review", "blocked"), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["merchant_id"], ["merchants.id"], name="fk_txn_merchant"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("merchant_id", "idempotency_key", name="uq_idempotency"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("idx_user_ref", "transactions", ["user_ref"])
    op.create_index("idx_merchant_created", "transactions", ["merchant_id", "created_at"])
    op.create_index("idx_status", "transactions", ["status"])

    op.create_table(
        "fraud_decisions",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("transaction_id", sa.CHAR(36), nullable=False),
        sa.Column("fraud_score", sa.DECIMAL(6, 4), nullable=False),
        sa.Column("decision", sa.Enum("approve", "review", "block"), nullable=False),
        sa.Column("model_version", sa.VARCHAR(64), nullable=True),
        sa.Column("rules_triggered", sa.JSON(), nullable=True),
        sa.Column("reasons", sa.JSON(), nullable=True),
        sa.Column("used_fallback", mysql.TINYINT(1), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.DECIMAL(8, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], name="fk_fd_transaction"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transaction_id", name="uq_fd_transaction"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "review_cases",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("transaction_id", sa.CHAR(36), nullable=False),
        sa.Column("assigned_to", sa.CHAR(36), nullable=True),
        sa.Column("status", sa.Enum("open", "in_progress", "resolved"), nullable=False, server_default="open"),
        sa.Column("priority", sa.SmallInteger(), nullable=False, server_default="5"),
        sa.Column("notes", sa.TEXT(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], name="fk_rc_transaction"),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"], name="fk_rc_analyst", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transaction_id", name="uq_rc_transaction"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("idx_rc_status", "review_cases", ["status"])

    op.create_table(
        "training_labels",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("transaction_id", sa.CHAR(36), nullable=False),
        sa.Column("review_case_id", sa.CHAR(36), nullable=True),
        sa.Column("label", sa.Enum("fraud", "legit"), nullable=False),
        sa.Column("labeled_by", sa.CHAR(36), nullable=False),
        sa.Column("notes", sa.TEXT(), nullable=True),
        sa.Column("source", sa.Enum("analyst", "simulator", "auto"), nullable=False, server_default="analyst"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], name="fk_tl_transaction"),
        sa.ForeignKeyConstraint(["labeled_by"], ["users.id"], name="fk_tl_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transaction_id", name="uq_tl_transaction"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "fraud_rules",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("name", sa.VARCHAR(255), nullable=False),
        sa.Column("description", sa.TEXT(), nullable=True),
        sa.Column("rule_type", sa.Enum("velocity", "amount", "geo", "device", "custom"), nullable=False),
        sa.Column("conditions", sa.JSON(), nullable=False),
        sa.Column("action", sa.Enum("block", "review", "flag"), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("is_active", mysql.TINYINT(1), nullable=False, server_default="1"),
        sa.Column("created_by", sa.CHAR(36), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_rule_user", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_rule_name"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "score_thresholds",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("merchant_id", sa.CHAR(36), nullable=True),
        sa.Column("review_above", sa.DECIMAL(6, 4), nullable=False, server_default="0.5000"),
        sa.Column("block_above", sa.DECIMAL(6, 4), nullable=False, server_default="0.8000"),
        sa.Column("updated_by", sa.CHAR(36), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["merchant_id"], ["merchants.id"], name="fk_thresh_merchant", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], name="fk_thresh_user", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("merchant_id", name="uq_threshold_merchant"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "model_versions",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("version", sa.VARCHAR(64), nullable=False),
        sa.Column("mlflow_run_id", sa.VARCHAR(64), nullable=True),
        sa.Column("artifact_path", sa.VARCHAR(512), nullable=True),
        sa.Column("stage", sa.Enum("staging", "production", "archived", "shadow"), nullable=False, server_default="staging"),
        sa.Column("traffic_pct", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("pr_auc", sa.DECIMAL(6, 4), nullable=True),
        sa.Column("recall_at_1fpr", sa.DECIMAL(6, 4), nullable=True),
        sa.Column("threshold", sa.DECIMAL(6, 4), nullable=True),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("promoted_by", sa.CHAR(36), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["promoted_by"], ["users.id"], name="fk_mv_user", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version", name="uq_model_version"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "drift_reports",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("model_version", sa.VARCHAR(64), nullable=False),
        sa.Column("report_date", sa.DateTime(), nullable=False),
        sa.Column("dataset_drift", mysql.TINYINT(1), nullable=False, server_default="0"),
        sa.Column("drift_score", sa.DECIMAL(6, 4), nullable=True),
        sa.Column("feature_drift", sa.JSON(), nullable=True),
        sa.Column("n_samples", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("idx_dr_date", "drift_reports", ["report_date"])

    op.create_table(
        "dead_letter_events",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("topic", sa.VARCHAR(255), nullable=False),
        sa.Column("partition_key", sa.VARCHAR(255), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.TEXT(), nullable=True),
        sa.Column("retry_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("idx_dle_topic", "dead_letter_events", ["topic"])
    op.create_index("idx_dle_created", "dead_letter_events", ["created_at"])

    # Default global threshold
    op.execute(
        "INSERT INTO score_thresholds (id, merchant_id, review_above, block_above) "
        "VALUES (UUID(), NULL, 0.5000, 0.8000)"
    )


def downgrade() -> None:
    op.drop_table("dead_letter_events")
    op.drop_table("drift_reports")
    op.drop_table("model_versions")
    op.drop_table("score_thresholds")
    op.drop_table("fraud_rules")
    op.drop_table("training_labels")
    op.drop_table("review_cases")
    op.drop_table("fraud_decisions")
    op.drop_table("transactions")
    op.drop_table("refresh_tokens")
    op.drop_table("api_keys")
    op.drop_table("users")
    op.drop_table("merchants")
