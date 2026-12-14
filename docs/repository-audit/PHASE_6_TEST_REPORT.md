# PHASE 6 TEST REPORT

## 1. Automated Python Suite (`.\.venv\Scripts\pytest.exe -v`)
- **Result:** **34 passed, 0 failed** in `8.69s`
- **New Phase 6 Tests (`tests/integration/test_phase6_async_and_validation.py`):**
  1. `test_async_job_enqueue_claim_concurrency_cancel_and_execute` — `PASSED` (enqueue `QUEUED`, atomic claim, `max_concurrency=1` blocking 2nd worker, `execute_research_job` completion, queued cancel, cooperative running cancel)
  2. `test_lease_expiry_recovery` — `PASSED` (expired lease reclaimed with `attempt == 2`)
  3. `test_async_api_202_and_validation` — `PASSED` (`422` on invalid `job_type`, `202 Accepted` with `worker_available=False`, `GET /api/research/jobs/{job_id}`, `GET /api/system/operations` confirming `PAPER` + `live_trading_enabled=false`)
  4. `test_options_restart_safe_dedup_and_news_persistence_separation` — `PASSED` (`OptionsSnapshotCollector` DB-backed dedup & `operational=True`; `/api/news/sources/health` separating `persisted_event_count=2` from `in_memory_loaded_count=1`)
  5. `test_ml_ci_and_strategy_sample_adequacy` — `PASSED` (`accuracy_ci_95`, training-prevalence `baseline_brier_score`, `COSTS_UNCONFIGURED` when `use_cost_model=False`)

## 2. Frontend TypeScript & Bundle Build
- `apps/dashboard`: `tsc -b && vite build` passed (`38 modules transformed`, `0` TypeScript errors, `dist/assets/index-HJc9opcW.js 451.14 kB`).

## 3. Live Production Smoke Tests (`https://ai-trading.stillworks.in`)
- `alembic upgrade head`: `2a1c4f9d8b10 -> 3b7e9a2c4f01` applied cleanly on PostgreSQL 16.
- `POST /api/history/backfill?instrument=CRUDEOIL&timeframe=1d&days_back=730`: `200 OK` (`515` valid bars, `725.0` days).
- `POST /api/research/jobs` (`ml_evaluate`): `202 Accepted` (`333.4ms`), worker completed `SUCCEEDED` in `20,218ms`.
- `OptionsSnapshotCollector` pilot: persisted `50` live `CRUDEOIL` legs (`osnap_01M9SYG6BXA0XPWMMXSR5GGXDG`), `total_snapshots_stored=2`.
