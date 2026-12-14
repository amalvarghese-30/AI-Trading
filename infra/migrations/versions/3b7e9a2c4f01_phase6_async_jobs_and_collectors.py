"""Phase 6 durable async research jobs and collector operational tables.

Revision ID: 3b7e9a2c4f01
Revises: 2a1c4f9d8b10
Create Date: 2026-12-14 14:46:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "3b7e9a2c4f01"
down_revision = "2a1c4f9d8b10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_jobs",
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("job_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("instrument", sa.String(length=64), nullable=False),
        sa.Column("timeframe", sa.String(length=8), nullable=False),
        sa.Column("dataset_version", sa.String(length=64), nullable=True),
        sa.Column("cost_schedule_version", sa.String(length=64), nullable=True),
        sa.Column("code_version", sa.String(length=64), nullable=True),
        sa.Column("seed", sa.Integer(), nullable=True),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("params_json", sa.JSON(), nullable=False),
        sa.Column("progress_pct", sa.Float(), nullable=True),
        sa.Column("stage", sa.String(length=160), nullable=True),
        sa.Column("stage_detail", sa.String(length=512), nullable=True),
        sa.Column("worker_id", sa.String(length=160), nullable=True),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("result_summary", sa.JSON(), nullable=True),
        sa.Column("result_ref", sa.String(length=64), nullable=True),
        sa.Column("runtime_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index("ix_rjob_status_created", "research_jobs", ["status", "created_at"])
    op.create_index("ix_rjob_type_created", "research_jobs", ["job_type", "created_at"])
    op.create_index("ix_rjob_lease", "research_jobs", ["status", "lease_expires_at"])
    op.create_index("ix_research_jobs_request_hash", "research_jobs", ["request_hash"])

    op.create_table(
        "research_job_events",
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stage", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("progress_pct", sa.Float(), nullable=True),
        sa.Column("message", sa.String(length=512), nullable=True),
        sa.ForeignKeyConstraint(["job_id"], ["research_jobs.job_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index("ix_rjob_ev_job_at", "research_job_events", ["job_id", "at"])

    op.create_table(
        "worker_heartbeats",
        sa.Column("worker_id", sa.String(length=160), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("current_job_id", sa.String(length=64), nullable=True),
        sa.Column("concurrency", sa.Integer(), nullable=False),
        sa.Column("last_completed_job_id", sa.String(length=64), nullable=True),
        sa.Column("last_error", sa.String(length=512), nullable=True),
        sa.PrimaryKeyConstraint("worker_id"),
    )

    op.create_table(
        "options_collection_runs",
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("root", sa.String(length=64), nullable=False),
        sa.Column("bucket_key", sa.String(length=160), nullable=False),
        sa.Column("snapshot_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("legs_requested", sa.Integer(), nullable=False),
        sa.Column("legs_validated", sa.Integer(), nullable=False),
        sa.Column("legs_rejected", sa.Integer(), nullable=False),
        sa.Column("source_provider", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=512), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("run_id"),
        sa.UniqueConstraint("bucket_key", name="uq_opt_col_bucket"),
    )
    op.create_index("ix_opt_col_root_at", "options_collection_runs", ["root", "attempted_at"])

    op.create_table(
        "tick_recording_sessions",
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("stop_reason", sa.String(length=160), nullable=True),
        sa.Column("recorded_count", sa.Integer(), nullable=False),
        sa.Column("dropped_count", sa.Integer(), nullable=False),
        sa.Column("bytes_written", sa.Integer(), nullable=False),
        sa.Column("files_count", sa.Integer(), nullable=False),
        sa.Column("last_tick_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=True),
        sa.PrimaryKeyConstraint("session_id"),
    )


def downgrade() -> None:
    op.drop_table("tick_recording_sessions")
    op.drop_index("ix_opt_col_root_at", table_name="options_collection_runs")
    op.drop_table("options_collection_runs")
    op.drop_table("worker_heartbeats")
    op.drop_index("ix_rjob_ev_job_at", table_name="research_job_events")
    op.drop_table("research_job_events")
    op.drop_index("ix_research_jobs_request_hash", table_name="research_jobs")
    op.drop_index("ix_rjob_lease", table_name="research_jobs")
    op.drop_index("ix_rjob_type_created", table_name="research_jobs")
    op.drop_index("ix_rjob_status_created", table_name="research_jobs")
    op.drop_table("research_jobs")
