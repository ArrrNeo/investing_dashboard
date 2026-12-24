"""add account_preferences table for custom account display names and visibility

Revision ID: add_account_preferences
Revises: add_forward_consensus_columns
Create Date: 2026-12-24
"""
from alembic import op
import sqlalchemy as sa

revision = "add_account_preferences"
down_revision = "add_forward_consensus_columns"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    return table_name in insp.get_table_names()


def upgrade():
    if not _has_table("account_preferences"):
        op.create_table(
            "account_preferences",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("app_users.id"), nullable=False),
            sa.Column("account_id", sa.String(), nullable=False),
            sa.Column("display_name", sa.String(), nullable=True),
            sa.Column("is_hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("user_id", "account_id", name="uq_account_preferences_user_account"),
        )
        op.create_index("ix_account_preferences_user_id", "account_preferences", ["user_id"])


def downgrade():
    if _has_table("account_preferences"):
        op.drop_table("account_preferences")
