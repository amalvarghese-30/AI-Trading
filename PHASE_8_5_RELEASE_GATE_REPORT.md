# PHASE 8.5 RELEASE GATE REPORT

**Overall Decision:** **`BLOCKED_BY_DATA_AVAILABILITY`** & **`BLOCKED_BY_SHADOW_EVIDENCE`**  
*(Research readiness is **not** production deployment authorization; ML/strategy status remains `NO_DEMONSTRATED_EDGE`.)*

| Gate | Status | Exact Evidence | What Remains |
|---|---|---|---|
| Provider retry reliability | **PASS** (mocked) | Phase 8.5.1 fixed all 3 `full_jitter_delay` `base_delay=` sites + semaphore sleep; 10/10 targeted tests pass | Optional owner-approved bounded live probe |
| Provider expired-contract history | **UNAVAILABLE / NOT_VERIFIED** | Docs show no expired options/tick archive; historical probe timed out (`TIMEOUT` != unsupported) | Verify live gateway during MCX hours or capture rollovers prospectively |
| Stored multi-expiry candles | **BLOCKED_BY_DATA_AVAILABILITY** | Production DB (`2026-12-15T19:17:30Z`) has `1` distinct `security_id` per series & `0` `contracts` rows | Capture >= 2 real expiries with `ContractRow` metadata |
| Contract identity & readiness | **PASS** | Fixture-exclusive thresholds, per-stream gap/duplicate checks, `NOT_MEASURABLE_FROM_NORMALIZED_TABLE` ordering | None on code branch |
| Shadow observations | **COLLECTING** | Production `shadow_decisions`: `1` `ABSTAINED`, `0` reconciled outcomes | Owner-approved Phase 9 prospective pilot |
| 60 IST sessions | **COLLECTING** | `1 / 60` in production (`59` deficit) | `59` more distinct IST observation sessions |
| 100 non-overlapping outcomes | **COLLECTING** | `0 / 100` in production (`100` deficit) | `100` non-overlapping reconciled outcomes |
| PostgreSQL 16 CI | **PASS** | `postgres16-validation` (5/5 mandatory tests) verified in CI | None |
| Backend suite | **PASS** | `106 passed, 5 skipped` locally; `backend-tests` in CI | None |
| Frontend build | **PASS** | `tsc -b && vite build` exited `0` (`2.12s`); `frontend-build` in CI | None |
| Safety invariants | **PASS** | `PAPER`, live disabled, auto-exec off, observer/collectors off, `0` orders | Maintain invariants |
