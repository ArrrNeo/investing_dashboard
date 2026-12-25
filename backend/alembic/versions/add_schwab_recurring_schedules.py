"""add recurring_schedules table for software-managed Schwab recurring buys

Revision ID: add_schwab_recurring_schedules
Revises: add_account_preferences
Create Date: 2026-12-24
"""
from alembic import op
import sqlalchemy as sa

revision = "add_schwab_recurring_schedules"
down_revision = "add_account_preferences"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    return table_name in insp.get_table_names()


def upgrade():
    if not _has_table("recurring_schedules"):
        op.create_table(
            "recurring_schedules",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("app_users.id"), nullable=False),
            sa.Column("broker_name", sa.String(), nullable=False, server_default="Schwab"),
            sa.Column("account_id", sa.String(), nullable=False),
            sa.Column("account_name", sa.String(), nullable=False),
            sa.Column("ticker", sa.String(), nullable=False),
            sa.Column("state", sa.String(), nullable=False, server_default="active"),
            sa.Column("frequency", sa.String(), nullable=False, server_default="daily"),
            sa.Column("amount", sa.Float(), nullable=False),
            sa.Column("source_of_funds", sa.String(), nullable=False, server_default="buying_power"),
            sa.Column("start_date", sa.String(), nullable=False),
            sa.Column("next_investment_date", sa.String(), nullable=True),
            sa.Column("last_executed_date", sa.String(), nullable=True),
            sa.Column("last_order_id", sa.String(), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("carryover_amount", sa.Float(), nullable=False, server_default="0"),
            sa.Column("total_invested", sa.Float(), nullable=False, server_default="0"),
            sa.Column("total_purchased_quantity", sa.Float(), nullable=False, server_default="0"),
            sa.Column("paused_reason", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_recurring_schedules_user_id", "recurring_schedules", ["user_id"])
        op.create_index("ix_recurring_schedules_account_id", "recurring_schedules", ["account_id"])
        op.create_index(
            "ix_recurring_schedules_next_investment_date",
            "recurring_schedules",
            ["next_investment_date"],
        )


def downgrade():
    if _has_table("recurring_schedules"):
        op.drop_table("recurring_schedules")
