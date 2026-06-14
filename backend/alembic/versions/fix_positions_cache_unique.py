"""fix positions_cache unique constraint to include asset_type

Revision ID: fix_positions_cache_unique
Revises: proactive_cache
Create Date: 2026-06-14
"""
from alembic import op
import sqlalchemy as sa

revision = "fix_positions_cache_unique"
down_revision = "proactive_cache"
branch_labels = None
depends_on = None


def upgrade():
    # Table is always empty at this point (newly created in proactive_cache migration).
    # Drop and recreate with the corrected unique constraint.
    op.drop_index("ix_positions_cache_user_id", "positions_cache")
    op.drop_table("positions_cache")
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
        sa.UniqueConstraint("user_id", "account_id", "ticker", "asset_type"),
    )
    op.create_index("ix_positions_cache_user_id", "positions_cache", ["user_id"])


def downgrade():
    pass
