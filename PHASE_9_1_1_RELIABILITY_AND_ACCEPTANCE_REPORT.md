# Phase 9.1.1 — EOD Evidence-Gate Integrity & Worker Scheduler Hardening

## 1. Branch, Commits, PR & Deployment State
- **Base Branch (`phase-9.1/cross-process-data-and-operations-reliability` / PR #3 head):** `5eaaa3e997630d261451d2987358b506988044f9`
- **Working Branch:** `phase-9.1.1/eod-gate-and-worker-scheduler-hardening`
- **Code Commit Tested in CI:** `22623e5fe4ea3dc341e4e53c6506a9890285490f`
- **Draft PR #4:** `https://github.com/amalvarghese-30/AI-Trading/pull/4` (`state=open`, `draft=True`, `merged=False`, `base=phase-9.1/cross-process-data-and-operations-reliability`, `head=phase-9.1.1/eod-gate-and-worker-scheduler-hardening`)
- **VPS Deployment Status:** `NOT_DEPLOYED` (production `my-vps` remains untouched on Phase 9 commit `598452e`).

## 2. Files Changed & Why
| File | Change |
|---|---|
| `services/operations/supervisor.py` | Fail-closed EOD risk gate (`RiskVerdict.PASS` + `authentic_market_data=True` + `is_simulation=False` + matching `decision_id`), `NO_DEMONSTRATED_EDGE` / non-`EDGE_DEMONSTRATED` ML hard blocker, token-boundary instrument matching (`CRUDEOIL` vs `CRUDEOILM`), `cutoff_validation` section, full 64-char content-addressed SHA-256 `input_hash` (`eod-evidence-v2`), bounded `load_control_overrides(limit=100)` |
| `apps/worker/main.py` | Independent `heartbeat_task` (`heartbeat_interval_s` / `snapshot_interval_s`), round-robin `backfill_queue` with `backfill_batch_budget_s` and `per_call_timeout_s`, per-service concurrency guards, cooperative `threading.Event` cancellation (`_run_thread_bounded`), and `STOP_PENDING` shutdown protection when background threads remain active |
| `tests/integration/test_phase9_1_reliability.py` | Updated `input_hash` length assertion from `16` to `64` |
| `tests/integration/test_phase9_1_1_hardening.py` | Added adversarial EOD gate tests (`test_eod_1_to_6`, `test_eod_7_to_14`), stalled backfill budget + `STOP_PENDING` shutdown test, and worker-process `restart_nonce` tests |

## 3. EOD Eligibility & Fail-Closed Decision Matrix
| Condition | `risk_status_category` / `ml_status` | `decision` | `execution_allowed` |
|---|---|---|---|
| Missing `RiskDecisionRow` or mismatched `decision_id` | `NOT_EVALUATED` | `NO_TRADE` | `false` |
| `RiskVerdict.REVIEW_REQUIRED` | `REVIEW_REQUIRED` | `NO_TRADE` | `false` |
| `RiskVerdict.BLOCK` | `BLOCK` | `NO_TRADE` | `false` |
| `authentic_market_data=False` or `is_simulation=True` | `PASS` (provenance blocked) | `NO_TRADE` | `false` |
| Missing `ModelEvaluationRow` or `NO_DEMONSTRATED_EDGE` / non-`EDGE_DEMONSTRATED` | `MISSING` / `NO_DEMONSTRATED_EDGE` | `NO_TRADE` | `false` |
| Evidence after `as_of` or mismatched instrument (`CRUDEOILM` vs `CRUDEOIL`) | Excluded in `cutoff_validation` | `NO_TRADE` | `false` |
| All gates pass + `EDGE_DEMONSTRATED` + `RiskVerdict.PASS` + no disagreements | `PASS` / `EDGE_DEMONSTRATED` | Consensus (`BUY`/`SELL`/`NO_TRADE`) | `false` (always) |

## 4. Canonical Input Hash Specification (`eod-evidence-v2`)
- Full 64-character lowercase SHA-256 hex digest over `json.dumps(canonical_snapshot, sort_keys=True, separators=(",", ":"), default=str)`.
- `canonical_snapshot` includes normalized `packet`, `decision_record`, `consensus`, sorted `agent_outputs_summary`, `ml_evaluation`, `options_evidence`, `risk_assessment`, `news_refs` (with `relevance_scope`), `shadow_summary`, `candles_stored_total`, `as_of`, and `instrument`.
- Verified in `test_eod_7_to_14_cutoff_isolation_mismatches_and_content_hash`: identical inputs yield identical 64-char digests; mutating `OptionsChainSnapshotRow.pcr` without changing `snapshot_id` changes `input_hash`.

## 5. Worker Scheduler, Cancellation, Shutdown & Restart Evidence
- **Aggregate Batch Budgets & Independent Heartbeat:** `test_worker_budget_stalled_backfill_cooperative_thread_and_shutdown` proved that a stalled backfill (`0.5s` per item) hits `backfill_batch_budget_s=0.12s` without starving `poll_news()` or `heartbeat_task`, while `execute_research_job` remains capped at `max_concurrency=1`.
- **Safe Shutdown (`STOP_PENDING`):** When `stop_event` fires while a DB-mutating `execute_research_job` thread is still blocked beyond `shutdown_grace_s=0.05s`, `run_worker()` exits with `clean_shutdown=False` and writes `WorkerHeartbeatRow.status == "STOP_PENDING"` (never `STOPPED`).
- **Worker-Process Restarts:** `test_worker_restart_nonce_semantics_for_restartable_services` proved `rst_1` / `rst_2` / `rst_3` clear `options_collector._seen_buckets` and `shadow_observer._last_attempt_at`, apply each nonce once, increment `restart_count` (`2` and `1`), and keep `tick_recorder` disabled when stopped.

## 6. Test, Alembic, Static Safety & CI Results
- **Focused Phase 9 + 9.1 + 9.1.1 Suite:** `14 passed, 1 warning in 7.67s`
- **Full Local Backend Suite:** `138 passed, 5 skipped, 6 warnings in 37.55s`
- **Alembic Heads:** `5d9e2c4a1f03 (head)` (no schema migration required)
- **Static Order-Call Check (`rg -n "place_order|submit_order|cancel_order|PaperBroker" services/operations/ apps/worker/`):** zero matches
- **GitHub Actions CI (`22623e5fe4ea3dc341e4e53c6506a9890285490f`):**
  - `push` (`50264426935`): https://github.com/amalvarghese-30/AI-Trading/actions/runs/50264426935 — `backend-tests` (`138 passed, 5 skipped`), `postgres16-validation` (`5 passed`), `frontend-build` (`success`)
  - `pull_request` (`50264481310`): https://github.com/amalvarghese-30/AI-Trading/actions/runs/50264481310 — all 3 jobs `success`

## 7. Safety Boundaries & Remaining Provider Limitations
- `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, `execution_allowed=false`, zero broker order-placement calls, and `OrderRow` count `0` across all tests.
- **NOT_DEPLOYED:** Production `my-vps` remains untouched.
- **Provider Limitation:** `mcx.stillworks.in` / Angel One SmartAPI provides active-contract history only; expired-contract and historical options-chain archives remain `UNAVAILABLE_BY_PROVIDER`.
