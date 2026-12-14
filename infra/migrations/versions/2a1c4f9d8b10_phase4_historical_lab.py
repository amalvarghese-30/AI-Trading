"""phase4 historical lab tables

Revision ID: 2a1c4f9d8b10
Revises: 1e0eef8b37e8
Create Date: 2026-12-14 13:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
import packages.db.base

revision: str = "2a1c4f9d8b10"
down_revision: str | None = "1e0eef8b37e8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "data_collection_jobs",
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("instrument", sa.String(length=64), nullable=False),
        sa.Column("contract_id", sa.String(length=64), nullable=True),
        sa.Column("timeframe", sa.String(length=8), nullable=False),
        sa.Column("requested_start", packages.db.base.UTCDateTime(), nullable=False),
        sa.Column("requested_end", packages.db.base.UTCDateTime(), nullable=False),
        sa.Column("actual_start", packages.db.base.UTCDateTime(), nullable=True),
        sa.Column("actual_end", packages.db.base.UTCDateTime(), nullable=True),
        sa.Column("cursor_end", packages.db.base.UTCDateTime(), nullable=True),
        sa.Column("records_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_inserted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicates_detected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invalid_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("missing_intervals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_provider", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", packages.db.base.UTCDateTime(), nullable=False),
        sa.Column("completed_at", packages.db.base.UTCDateTime(), nullable=True),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index("ix_dcj_inst_tf", "data_collection_jobs", ["instrument", "timeframe", "started_at"])

    op.create_table(
        "options_chain_snapshots",
        sa.Column("snapshot_id", sa.String(length=64), nullable=False),
        sa.Column("root", sa.String(length=64), nullable=False),
        sa.Column("expiry", sa.String(length=16), nullable=False),
        sa.Column("underlying_ltp", sa.Float(), nullable=True),
        sa.Column("atm_strike", sa.Float(), nullable=True),
        sa.Column("pcr", sa.Float(), nullable=True),
        sa.Column("max_pain_strike", sa.Float(), nullable=True),
        sa.Column("total_call_oi", sa.Float(), nullable=True),
        sa.Column("total_put_oi", sa.Float(), nullable=True),
        sa.Column("iv_skew", sa.Float(), nullable=True),
        sa.Column("data_status", sa.String(length=64), nullable=False),
        sa.Column("legs_payload", packages.db.base.JSONColumn(), nullable=True),
        sa.Column("captured_at", packages.db.base.UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("snapshot_id"),
    )
    op.create_index("ix_opt_snap_root_time", "options_chain_snapshots", ["root", "captured_at"])

    op.create_table(
        "dataset_versions",
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("instrument", sa.String(length=64), nullable=False),
        sa.Column("timeframe", sa.String(length=8), nullable=False),
        sa.Column("feature_version", sa.String(length=32), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("start_at", packages.db.base.UTCDateTime(), nullable=True),
        sa.Column("end_at", packages.db.base.UTCDateTime(), nullable=True),
        sa.Column("data_hash", sa.String(length=64), nullable=False),
        sa.Column("payload", packages.db.base.JSONColumn(), nullable=True),
        sa.Column("created_at", packages.db.base.UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("dataset_id"),
    )

    op.create_table(
        "agent_attribution_runs",
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("dataset_id", sa.String(length=64), nullable=True),
        sa.Column("instrument", sa.String(length=64), nullable=False),
        sa.Column("timeframe", sa.String(length=8), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payload", packages.db.base.JSONColumn(), nullable=True),
        sa.Column("created_at", packages.db.base.UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("run_id"),
    )

    op.create_table(
        "news_market_reactions",
        sa.Column("reaction_id", sa.String(length=64), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("instrument", sa.String(length=64), nullable=False),
        sa.Column("horizon", sa.String(length=16), nullable=False),
        sa.Column("initial_price", sa.Float(), nullable=True),
        sa.Column("subsequent_price", sa.Float(), nullable=True),
        sa.Column("return_pct", sa.Float(), nullable=True),
        sa.Column("max_favorable_pct", sa.Float(), nullable=True),
        sa.Column("max_adverse_pct", sa.Float(), nullable=True),
        sa.Column("regime", sa.String(length=160), nullable=True),
        sa.Column("created_at", packages.db.base.UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("reaction_id"),
    )
    op.create_index("ix_nmr_event_horizon", "news_market_reactions", ["event_id", "horizon"])


def downgrade() -> None:
    op.drop_index("ix_nmr_event_horizon", table_name="news_market_reactions")
    op.drop_table("news_market_reactions")
    op.drop_table("agent_attribution_runs")
    op.drop_table("dataset_versions")
    op.drop_index("ix_opt_snap_root_time", table_name="options_chain_snapshots")
    op.drop_table("options_chain_snapshots")
    op.drop_index("ix_dcj_inst_tf", table_name="data_collection_jobs")
    op.drop_table("data_collection_jobs")
