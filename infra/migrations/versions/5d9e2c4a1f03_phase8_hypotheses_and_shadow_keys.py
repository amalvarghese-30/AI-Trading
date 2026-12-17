"""Phase 8 hypothesis registry and idempotent shadow decision columns.

Revision ID: 5d9e2c4a1f03
Revises: 4c8f1b3d9e02
Create Date: 2026-12-14 16:02:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "5d9e2c4a1f03"
down_revision = "4c8f1b3d9e02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("shadow_decisions") as batch_op:
        batch_op.add_column(sa.Column("decision_key", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("security_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("overlap_group_id", sa.String(length=64), nullable=True))
        batch_op.create_unique_constraint("uq_shd_decision_key", ["decision_key"])

    op.create_table(
        "hypothesis_registry",
        sa.Column("hypothesis_id", sa.String(length=64), nullable=False),
        sa.Column("family", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("strategy_id", sa.String(length=64), nullable=False),
        sa.Column("instrument", sa.String(length=64), nullable=False),
        sa.Column("timeframe", sa.String(length=8), nullable=False),
        sa.Column("primary_metric", sa.String(length=64), nullable=False),
        sa.Column("cost_schedule_version", sa.String(length=64), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("params_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("result_summary", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("hypothesis_id"),
    )
    op.create_index("ix_hyp_family_created", "hypothesis_registry", ["family", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_hyp_family_created", table_name="hypothesis_registry")
    op.drop_table("hypothesis_registry")
    with op.batch_alter_table("shadow_decisions") as batch_op:
        batch_op.drop_constraint("uq_shd_decision_key", type_="unique")
        batch_op.drop_column("overlap_group_id")
        batch_op.drop_column("security_id")
        batch_op.drop_column("decision_key")
