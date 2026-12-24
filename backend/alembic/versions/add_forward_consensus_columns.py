"""add forward consensus columns to ticker_fundamentals and valuation_history

Revision ID: add_forward_consensus_columns
Revises: add_trading_tables
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa

revision = "add_forward_consensus_columns"
down_revision = "add_trading_tables"
branch_labels = None
depends_on = None


def _has_column(table_name: str, column_name: str) -> bool:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = [c["name"] for c in insp.get_columns(table_name)]
    return column_name in cols


def upgrade():
    if not _has_column("ticker_fundamentals", "forward_pe"):
        op.add_column("ticker_fundamentals", sa.Column("forward_pe", sa.Float(), nullable=True))
    if not _has_column("ticker_fundamentals", "forward_rev_growth"):
        op.add_column("ticker_fundamentals", sa.Column("forward_rev_growth", sa.Float(), nullable=True))
    if not _has_column("ticker_fundamentals", "eps_rev_30d"):
        op.add_column("ticker_fundamentals", sa.Column("eps_rev_30d", sa.Integer(), nullable=True))
    if not _has_column("valuation_history", "forward_pe"):
        op.add_column("valuation_history", sa.Column("forward_pe", sa.Float(), nullable=True))


def downgrade():
    with op.batch_alter_table("valuation_history") as batch_op:
        if _has_column("valuation_history", "forward_pe"):
            batch_op.drop_column("forward_pe")
    with op.batch_alter_table("ticker_fundamentals") as batch_op:
        for col in ("eps_rev_30d", "forward_rev_growth", "forward_pe"):
            if _has_column("ticker_fundamentals", col):
                batch_op.drop_column(col)
