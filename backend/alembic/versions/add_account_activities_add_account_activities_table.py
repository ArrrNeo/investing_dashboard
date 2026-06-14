"""add_account_activities_table

Revision ID: add_account_activities
Revises: global_groups
Create Date: 2026-06-13
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_account_activities'
down_revision = 'global_groups'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account_activities",
        sa.Column("id", sa.String(), nullable=False, primary_key=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("app_users.id"), nullable=False),
        sa.Column("account_id", sa.String(), nullable=False),
        sa.Column("account_name", sa.String(), nullable=True),
        sa.Column("ticker", sa.String(), nullable=True),
        sa.Column("type", sa.String(), nullable=True),
        sa.Column("units", sa.Float(), nullable=True),
        sa.Column("price", sa.Float(), nullable=True),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.Column("fee", sa.Float(), nullable=True),
        sa.Column("trade_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_account_activities_user_id", "account_activities", ["user_id"])
    op.create_index("ix_account_activities_account_id", "account_activities", ["account_id"])
    op.create_index("ix_account_activities_ticker", "account_activities", ["ticker"])
    op.create_index("ix_account_activities_trade_date", "account_activities", ["trade_date"])


def downgrade() -> None:
    op.drop_table("account_activities")
