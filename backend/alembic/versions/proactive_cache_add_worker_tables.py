"""proactive_cache: add worker tables

Revision ID: proactive_cache
Revises: add_account_activities
Create Date: 2026-06-14
"""
from alembic import op
import sqlalchemy as sa

revision = "proactive_cache"
down_revision = "add_account_activities"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "positions_cache",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("user_id", sa.String, sa.ForeignKey("app_users.id"), nullable=False),
        sa.Column("account_id", sa.String, nullable=False),
        sa.Column("account_name", sa.String, nullable=False),
        sa.Column("ticker", sa.String, nullable=False),
        sa.Column("asset_type", sa.String, nullable=False),
        sa.Column("units", sa.Float, nullable=False),
        sa.Column("price", sa.Float, nullable=False),
        sa.Column("cost_basis", sa.Float, nullable=False),
        sa.Column("market_value", sa.Float, nullable=False),
        sa.Column("unrealized_pnl", sa.Float, nullable=False),
        sa.Column("unrealized_pnl_pct", sa.Float, nullable=False),
        sa.Column("description", sa.String, nullable=True),
        sa.Column("option_type", sa.String, nullable=True),
        sa.Column("strike_price", sa.Float, nullable=True),
        sa.Column("expiry_date", sa.String, nullable=True),
        sa.Column("days_to_expiry", sa.Integer, nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "account_id", "ticker"),
    )
    op.create_index("ix_positions_cache_user_id", "positions_cache", ["user_id"])

    op.create_table(
        "ticker_market_data",
        sa.Column("ticker", sa.String, primary_key=True),
        sa.Column("rsi", sa.Float, nullable=True),
        sa.Column("week_52_high", sa.Float, nullable=True),
        sa.Column("week_52_low", sa.Float, nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "ticker_details",
        sa.Column("ticker", sa.String, primary_key=True),
        sa.Column("name", sa.String, nullable=True),
        sa.Column("sector", sa.String, nullable=True),
        sa.Column("industry", sa.String, nullable=True),
        sa.Column("market_cap", sa.Float, nullable=True),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "ticker_fundamentals",
        sa.Column("ticker", sa.String, primary_key=True),
        sa.Column("pe_ratio", sa.Float, nullable=True),
        sa.Column("ps_ratio", sa.Float, nullable=True),
        sa.Column("revenue_growth", sa.Float, nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "worker_jobs",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("user_id", sa.String, sa.ForeignKey("app_users.id"), nullable=True),
        sa.Column("job_type", sa.String, nullable=False),
        sa.Column("target", sa.String, nullable=True),
        sa.Column("priority", sa.Integer, nullable=False, default=2),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text, nullable=True),
    )
    op.create_index("ix_worker_jobs_user_id", "worker_jobs", ["user_id"])
    op.create_index("ix_worker_jobs_priority", "worker_jobs", ["priority"])


def downgrade():
    op.drop_table("worker_jobs")
    op.drop_table("ticker_fundamentals")
    op.drop_table("ticker_details")
    op.drop_table("ticker_market_data")
    op.drop_index("ix_positions_cache_user_id", "positions_cache")
    op.drop_table("positions_cache")
