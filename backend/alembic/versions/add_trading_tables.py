"""add trading desk tables and broker connection trading metadata

Revision ID: add_trading_tables
Revises: fix_positions_cache_unique
Create Date: 2026-12-19
"""
from alembic import op
import sqlalchemy as sa

revision = "add_trading_tables"
down_revision = "fix_positions_cache_unique"
branch_labels = None
depends_on = None


def _has_column(table_name: str, column_name: str) -> bool:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = [c["name"] for c in insp.get_columns(table_name)]
    return column_name in cols


def _has_table(table_name: str) -> bool:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    return table_name in insp.get_table_names()


def upgrade():
    if not _has_column("broker_connections", "connection_type"):
        op.add_column(
            "broker_connections",
            sa.Column("connection_type", sa.String(), nullable=False, server_default="read"),
        )
    if not _has_column("broker_connections", "allows_trading"):
        op.add_column(
            "broker_connections",
            sa.Column("allows_trading", sa.Boolean(), nullable=False, server_default=sa.false()),
        )

    if not _has_table("trading_settings"):
        op.create_table(
            "trading_settings",
            sa.Column("user_id", sa.String(), sa.ForeignKey("app_users.id"), primary_key=True),
            sa.Column("dry_run_mode", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("max_order_notional", sa.Float(), nullable=False, server_default="10000.0"),
            sa.Column("require_confirmation", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("allow_extended_hours", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )

    if not _has_table("dry_run_orders"):
        op.create_table(
            "dry_run_orders",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("app_users.id"), nullable=False),
            sa.Column("account_id", sa.String(), nullable=False),
            sa.Column("account_name", sa.String(), nullable=False),
            sa.Column("broker_name", sa.String(), nullable=False),
            sa.Column("ticker", sa.String(), nullable=False),
            sa.Column("side", sa.String(), nullable=False),
            sa.Column("order_type", sa.String(), nullable=False),
            sa.Column("quantity", sa.Float(), nullable=False),
            sa.Column("limit_price", sa.Float(), nullable=True),
            sa.Column("stop_price", sa.Float(), nullable=True),
            sa.Column("average_price", sa.Float(), nullable=True),
            sa.Column("time_in_force", sa.String(), nullable=False, server_default="day"),
            sa.Column("extended_hours", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("state", sa.String(), nullable=False, server_default="working"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_dry_run_orders_user_id", "dry_run_orders", ["user_id"])
        op.create_index("ix_dry_run_orders_account_id", "dry_run_orders", ["account_id"])

    if not _has_table("order_audit_log"):
        op.create_table(
            "order_audit_log",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("app_users.id"), nullable=False),
            sa.Column("timestamp", sa.DateTime(timezone=True), nullable=True),
            sa.Column("action", sa.String(), nullable=False),
            sa.Column("broker_name", sa.String(), nullable=False),
            sa.Column("account_id", sa.String(), nullable=False),
            sa.Column("account_name", sa.String(), nullable=False),
            sa.Column("symbol", sa.String(), nullable=True),
            sa.Column("side", sa.String(), nullable=True),
            sa.Column("order_type", sa.String(), nullable=True),
            sa.Column("quantity", sa.Float(), nullable=True),
            sa.Column("limit_price", sa.Float(), nullable=True),
            sa.Column("stop_price", sa.Float(), nullable=True),
            sa.Column("time_in_force", sa.String(), nullable=True),
            sa.Column("estimated_notional", sa.Float(), nullable=True),
            sa.Column("dry_run", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("broker_order_id", sa.String(), nullable=True),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("message", sa.Text(), nullable=True),
            sa.Column("raw_response", sa.Text(), nullable=True),
        )
        op.create_index("ix_order_audit_log_user_id", "order_audit_log", ["user_id"])
        op.create_index("ix_order_audit_log_timestamp", "order_audit_log", ["timestamp"])
        op.create_index("ix_order_audit_log_account_id", "order_audit_log", ["account_id"])


def downgrade():
    op.drop_table("order_audit_log")
    op.drop_table("dry_run_orders")
    op.drop_table("trading_settings")
    op.drop_column("broker_connections", "allows_trading")
    op.drop_column("broker_connections", "connection_type")
