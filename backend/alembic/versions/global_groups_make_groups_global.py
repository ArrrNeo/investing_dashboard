"""make_groups_global

Revision ID: global_groups
Revises: 46eca71ffcc3
Create Date: 2026-06-13

Make groups user-scoped (not account-scoped):
  - groups: drop account_id column
  - position_groups: drop account_id column, unique constraint → (group_id, ticker)
  - Deduplicate position_groups keeping first occurrence of (group_id, ticker)
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = 'global_groups'
down_revision = '46eca71ffcc3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # ── Deduplicate position_groups: keep one row per (group_id, ticker) ──────
    # Delete all but the earliest id for each (group_id, ticker) pair
    conn.execute(text("""
        DELETE FROM position_groups
        WHERE id NOT IN (
            SELECT MIN(id) FROM position_groups GROUP BY group_id, ticker
        )
    """))

    # ── Rebuild groups table without account_id ───────────────────────────────
    with op.batch_alter_table("groups") as batch:
        batch.drop_column("account_id")

    # ── Rebuild position_groups without account_id, new unique constraint ─────
    with op.batch_alter_table("position_groups") as batch:
        batch.drop_column("account_id")
        batch.create_unique_constraint("uq_position_groups_group_ticker", ["group_id", "ticker"])


def downgrade() -> None:
    with op.batch_alter_table("position_groups") as batch:
        batch.drop_constraint("uq_position_groups_group_ticker", type_="unique")
        batch.add_column(sa.Column("account_id", sa.String(), nullable=True))

    with op.batch_alter_table("groups") as batch:
        batch.add_column(sa.Column("account_id", sa.String(), nullable=True))
