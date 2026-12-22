"""Phase 10 options-only explicit identity, position effect, and P&L columns.

Revision ID: 6e0f3a2b8c04
Revises: 5d9e2c4a1f03
Create Date: 2026-12-22 23:55:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "6e0f3a2b8c04"
down_revision = "5d9e2c4a1f03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("asset_class", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("option_type", sa.String(length=4), nullable=True))
        batch_op.add_column(sa.Column("strike_inr", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("trading_symbol", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("position_effect", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("units_per_lot", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("tick_size_inr", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("exit_trigger", sa.String(length=32), nullable=True))

    with op.batch_alter_table("fills") as batch_op:
        batch_op.add_column(sa.Column("canonical_symbol", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("trading_symbol", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("option_type", sa.String(length=4), nullable=True))
        batch_op.add_column(sa.Column("strike_inr", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("position_effect", sa.String(length=16), nullable=True))

    with op.batch_alter_table("positions") as batch_op:
        batch_op.add_column(sa.Column("asset_class", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("option_type", sa.String(length=4), nullable=True))
        batch_op.add_column(sa.Column("strike_inr", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("trading_symbol", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("position_effect", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("units_per_lot", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("realized_pnl_inr", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("fees_inr", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("origin", sa.String(length=64), nullable=True))

    # Preserve existing rows without re-labelling historical futures as options
    op.create_index("ix_orders_option_lookup", "orders", ["instrument", "option_type", "strike_inr", "created_at"])
    op.create_index("ix_positions_option_lookup", "positions", ["security_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_positions_option_lookup", table_name="positions")
    op.drop_index("ix_orders_option_lookup", table_name="orders")
    with op.batch_alter_table("positions") as batch_op:
        for col in ("origin", "fees_inr", "realized_pnl_inr", "units_per_lot", "position_effect", "trading_symbol", "strike_inr", "option_type", "asset_class"):
            batch_op.drop_column(col)
    with op.batch_alter_table("fills") as batch_op:
        for col in ("position_effect", "strike_inr", "option_type", "trading_symbol", "canonical_symbol"):
            batch_op.drop_column(col)
    with op.batch_alter_table("orders") as batch_op:
        for col in ("exit_trigger", "tick_size_inr", "units_per_lot", "position_effect", "trading_symbol", "strike_inr", "option_type", "asset_class"):
            batch_op.drop_column(col)
