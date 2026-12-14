"""Phase 7 shadow decision ledger table.

Revision ID: 4c8f1b3d9e02
Revises: 3b7e9a2c4f01
Create Date: 2026-12-14 15:32:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "4c8f1b3d9e02"
down_revision = "3b7e9a2c4f01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shadow_decisions",
        sa.Column("decision_id", sa.String(length=64), nullable=False),
        sa.Column("instrument", sa.String(length=64), nullable=False),
        sa.Column("timeframe", sa.String(length=8), nullable=False),
        sa.Column("dataset_version", sa.String(length=64), nullable=True),
        sa.Column("regime", sa.String(length=64), nullable=False),
        sa.Column("regime_version", sa.String(length=64), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=True),
        sa.Column("exit_price", sa.Float(), nullable=True),
        sa.Column("outcome_horizon_bars", sa.Integer(), nullable=True),
        sa.Column("hypothetical_gross_pnl_inr", sa.Float(), nullable=True),
        sa.Column("hypothetical_net_pnl_inr", sa.Float(), nullable=True),
        sa.Column("cost_schedule_version", sa.String(length=64), nullable=False),
        sa.Column("risk_verdict", sa.String(length=64), nullable=False),
        sa.Column("no_trade_reason", sa.String(length=512), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("feature_cutoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("decision_id"),
    )
    op.create_index("ix_shd_inst_status", "shadow_decisions", ["instrument", "status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_shd_inst_status", table_name="shadow_decisions")
    op.drop_table("shadow_decisions")
