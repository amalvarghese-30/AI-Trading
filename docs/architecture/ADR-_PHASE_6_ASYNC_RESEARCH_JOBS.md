# ADR: Phase 6 Durable Asynchronous Research Jobs

**Status:** Accepted  
**Date:** 2026-12-14  

## 1. Context
Full strategy comparisons (`POST /api/strategies/compare`) across `3,625` 15m bars consumed ~99.8% CPU inside the single-process `api` container and exceeded Cloudflare's 100s proxy timeout (`HTTP 504`). Running heavy quant/ML/Monte Carlo workloads inline in FastAPI request handlers degrades interactive API responsiveness.

## 2. Decision
Use a **PostgreSQL-backed durable job queue** (compatible with SQLite for local unit/integration tests) executed by a **dedicated `worker` container** (`apps/worker/main.py`) with `max_concurrency = 1` for heavy research jobs. Do **not** introduce Celery, RabbitMQ, or Kafka.

### Key Design Choices
1. **Schema (`ResearchJobRow`, `ResearchJobEventRow`, `WorkerHeartbeatRow`):**
   - `research_jobs`: stores `job_id`, `job_type`, `status` (`QUEUED`, `CLAIMED`, `RUNNING`, `CANCEL_REQUESTED`, `SUCCEEDED`, `PARTIAL`, `FAILED`, `CANCELLED`), `actor`, `params_json`, `request_hash`, `instrument`, `timeframe`, `dataset_version`, `cost_schedule_version`, `seed`, `progress_pct`, `stage`, `stage_detail`, `worker_id`, `attempt`, `max_attempts`, `lease_expires_at`, `heartbeat_at`, `cancel_requested`, `error_code`, `error_message`, `result_summary`, `result_ref`, `created_at`, `started_at`, `completed_at`, `updated_at`.
   - `research_job_events`: ordered stage/checkpoint events (`event_id`, `job_id`, `at`, `stage`, `status`, `progress_pct`, `message`).
   - `worker_heartbeats`: `worker_id`, `version`, `status`, `started_at`, `last_heartbeat_at`, `current_job_id`, `concurrency`, `last_completed_job_id`, `last_error`.
2. **Atomic Claim & Global Concurrency = 1:**
   - Before claiming, check whether any row in `research_jobs` is in `('CLAIMED', 'RUNNING', 'CANCEL_REQUESTED')` with a non-expired `lease_expires_at`. If so, do not claim another heavy job.
   - On PostgreSQL, claim the oldest `QUEUED` job (or expired-lease `CLAIMED`/`RUNNING` job with `attempt < max_attempts`) using `with_for_update(skip_locked=True)`. On SQLite (dev/test), perform an atomic `UPDATE ... WHERE job_id = ... AND status = 'QUEUED'` and verify `rowcount == 1`.
3. **Leases, Heartbeats & Crash Recovery:**
   - Default lease TTL = `120s`; worker renews `heartbeat_at` and `lease_expires_at` at safe checkpoints.
   - Expired leases with `attempt < max_attempts` are reclaimed cleanly; idempotency keys (`request_hash` / `job_id`) prevent duplicate result persistence.
   - Non-retryable errors (`ValueError`, validation errors, `CANCELLED`) transition straight to `FAILED` / `CANCELLED`.
4. **Cooperative Cancellation:**
   - `POST /api/research/jobs/{job_id}/cancel` sets `cancel_requested = True` and transitions `QUEUED` → `CANCELLED` immediately, or `CLAIMED`/`RUNNING` → `CANCEL_REQUESTED`.
   - Worker checks `cancel_requested` between strategy evaluations / folds / simulation batches and exits cleanly as `CANCELLED` without writing partial false results.
5. **Worker Unavailability Behaviour:**
   - `POST /api/research/jobs` always persists `QUEUED` and returns `HTTP 202 Accepted` with `worker_available` indicator. Never falls back to synchronous execution.
6. **Resource Ceilings (VPS Protection):**
   - Worker container capped at `cpus: "0.75"`, `mem_limit: 896m`, `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`.
   - Maximum queued jobs cap (`max_queued_jobs = 20`) enforced on enqueue (`HTTP 429` / `409` when exceeded).

## 3. Consequences
- API remains responsive (`< 500ms`) during heavy research runs.
- Existing SQLite tests remain fast and supported alongside PostgreSQL production concurrency.
