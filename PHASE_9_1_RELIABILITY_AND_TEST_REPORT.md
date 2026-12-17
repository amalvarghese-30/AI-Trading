# Phase 9.1 — Cross-Process Data Visibility, Worker Fairness & Operational Truthfulness

## 1. Branch, Commit, PR & Deployment State
- **Starting Phase 9 SHA:** `c37d2166cda91b7eb1ac69930f1ae358bf24d4df` (`phase-9/live-autonomous-operations`)
- **Code Commit Tested in CI:** `45d10ecdf2972c25d80c4d3c287a9b29853cc9b7`
- **Branch:** `phase-9.1/cross-process-data-and-operations-reliability`
- **Draft PR #3:** `https://github.com/amalvarghese-30/AI-Trading/pull/3` (`state=open`, `draft=True`, `base=phase-9/live-autonomous-operations`)
- **Draft PR #2 (Phase 9):** Left open, draft, unmerged (`c37d2166cda91b7eb1ac69930f1ae358bf24d4df`).
- **VPS Deployment Status:** `NOT_DEPLOYED` (production `my-vps` remains on Phase 9 commit `598452e` per Phase 9.1 no-deploy rule).

## 2. Finding-by-Finding Resolution Summary (A–E)
| Finding | Root Cause | Resolution | Files Changed |
|---|---|---|---|
| **A: Cross-process data visibility** | Separate API & worker containers kept in-memory `NewsArchive`, `latest_agent_outputs`, `latest_ensemble`, and `latest_decision` | Added DB-backed `query_news_events()`, `hydrate_news_archive()`, `save_ensemble_and_agents()`, `load_latest_agents_and_ensemble()`, and `load_latest_decision_bundle()` | `packages/db/repository.py`, `apps/api/state.py`, `apps/api/main.py` |
| **B: Worker queue starvation** | `apps/worker/main.py` executed `execute_research_job()` synchronously and `continue`-skipped periodic ops | Moved claimed job execution into background `active_job_task` (`max_concurrency=1`), added coalesced `next_due` scheduling, `backfill_inflight` guard, and per-operation `asyncio.wait_for` timeouts | `apps/worker/main.py` |
| **C: Stale `RUNNING` & conflated freshness** | Enabled services initialized `RUNNING` before first success, and worker death left stale `RUNNING` snapshots | Separated `status`, `activity_state`, and `data_freshness`; enforced `AWAITING_FIRST_SUCCESS` until first attempt, worker-heartbeat staleness downgrade (`WORKER_STALE`), session-aware alerts, and separate `news_sources` breakdown | `services/operations/supervisor.py`, `apps/dashboard/src/App.tsx` |
| **D: `restart` behaved like `start`** | `POST /api/system/services/{id}/restart` only persisted `enabled=True` | Restricted `restart` to `RESTARTABLE_SERVICE_IDS` (`422` for container-level services) and implemented `restart_nonce` + real task/client teardown & recreation | `apps/api/main.py`, `apps/worker/main.py`, `services/operations/supervisor.py` |
| **E: EOD synthesis depth** | `generate_eod_synthesis_report()` read only one latest packet and 10 events | Upgraded to cutoff-safe (`as_of`) multi-source synthesis over `EnsembleRunRow`, `DecisionPacketRow`, `ModelEvaluationRow`, `OptionsChainSnapshotRow`, `RiskDecisionRow`, `ShadowDecisionRow`, and sanitized `NewsEventRow` with `input_hash`, `prompt_version="eod-synthesis-v1"`, and `execution_allowed=False` | `services/operations/supervisor.py` |

## 3. Verification & CI Evidence
- **Focused Phase 9 + 9.1 Tests (`test_phase9_1_reliability.py` + `test_phase9_autonomous_operations.py`):** `10 passed, 1 warning in 3.70s`
- **Full Backend Suite (Local):** `134 passed, 5 skipped, 6 warnings in 42.20s`
- **Frontend Build (`cd apps/dashboard && npm run build`):** `tsc -b && vite build` exited `0`, `38 modules transformed`, `built in 2.70s`
- **Alembic Head:** `5d9e2c4a1f03 (head)` (no schema migration required)
- **GitHub Actions CI (`45d10ecdf2972c25d80c4d3c287a9b29853cc9b7`):**
  - `push` (`50151740182`): https://github.com/amalvarghese-30/AI-Trading/actions/runs/50151740182 — `backend-tests` (`134 passed, 5 skipped`), `postgres16-validation` (`5 passed`), `frontend-build` (`success`)
  - `pull_request` (`50151801339`): https://github.com/amalvarghese-30/AI-Trading/actions/runs/50151801339 — all 3 jobs `success`

## 4. Safety & Provider Boundaries
- `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, zero broker order-placement calls, `OrderRow` count `0` across all tests.
- Provider limitation remains unchanged: `mcx.stillworks.in` / Angel One SmartAPI supplies active-contract history only; expired-contract and historical options-chain archives remain `UNAVAILABLE_BY_PROVIDER`.
