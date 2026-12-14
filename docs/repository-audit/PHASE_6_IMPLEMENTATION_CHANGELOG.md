# PHASE 6 IMPLEMENTATION CHANGELOG

## 1. Database & Migrations
- `packages/db/models.py`: Added `ResearchJobRow`, `ResearchJobEventRow`, `WorkerHeartbeatRow`, `OptionsCollectionRunRow` (`uq_opt_col_bucket`), and `TickRecordingSessionRow`.
- `infra/migrations/versions/3b7e9a2c4f01_phase6_async_jobs_and_collectors.py`: Additive, reversible migration (`2a1c4f9d8b10 -> 3b7e9a2c4f01`) applied to production PostgreSQL 16.

## 2. Backend & Worker
- `services/research/jobs.py`: Durable async research job queue, `FOR UPDATE SKIP LOCKED` / atomic claim, `max_concurrency=1`, lease expiry recovery, cooperative cancellation, worker heartbeats, and job executor.
- `apps/worker/main.py`: Rebuilt as a bounded single-process research worker (`OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`) with graceful `SIGTERM`/`SIGINT` shutdown.
- `docker-compose.yml`: Added `cpus: 0.75`, `mem_limit: 896m`, and single-thread BLAS env vars to `worker`.
- `apps/api/main.py`: Added `POST /api/research/jobs` (`202 Accepted`), `GET /api/research/jobs`, `GET /api/research/jobs/{job_id}`, `POST /api/research/jobs/{job_id}/cancel`, `GET /api/research/jobs/{job_id}/result`, `GET /api/research/worker/status`, `GET /api/system/operations`, `version`/`commit` in `/api/health`, fixed `days_back` daily limit (`1825` for `1d`), and persisted DB news/source metrics in `/api/news/sources/health`.
- `apps/api/state.py`: Persisted `poll_news()` events into `NewsEventRow` in PostgreSQL.
- `services/market_data/backfill.py`: Added `gap_taxonomy`, `requested_calendar_span_days`, and `actual_calendar_span_days`.
- `services/research/lab.py`: Added DB-backed `OptionsCollectionRunRow` duplicate suppression, `operational` status, `sample_adequacy` labels (`INSUFFICIENT_SAMPLE`, `EXPLORATORY_ONLY`, `EVALUATION_ELIGIBLE`, `COSTS_UNCONFIGURED`), per-strategy `progress_cb`, and separated `news_persisted_count` vs `news_in_memory_loaded_count` in `build_daily_data_quality_report()`.
- `services/strategies/ml_baseline.py`: Added training-fold prevalence Brier baseline (no test leakage) and 95% Wilson CI (`accuracy_ci_95`).

## 3. Frontend & Tests
- `apps/dashboard/src/App.tsx`: Added Research Jobs & System Operations section with async enqueue (`POST /api/research/jobs`), live job status/progress/cancel/open-result controls, and worker/DB/disk telemetry.
- `tests/integration/test_phase6_async_and_validation.py`: Added 5 Phase 6 integration tests (`34/34` total passing).
