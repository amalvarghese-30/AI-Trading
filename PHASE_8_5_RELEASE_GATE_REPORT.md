# PHASE 8.5 RELEASE GATE REPORT

**Overall Decision:** **`BLOCKED_BY_DATA_AVAILABILITY`** & **`BLOCKED_BY_SHADOW_EVIDENCE`**  
*(Research readiness is **not** production deployment authorization.)*

| Gate | Status | Exact Evidence | What Remains |
|---|---|---|---|
| Provider expired-contract history | **UNAVAILABLE / NOT_VERIFIED** | Docs show no expired options/tick history; live probe timed out (`ReadTimeout` at `2026-12-15T19:17Z`) | Verify live gateway contract list during MCX hours or capture rollovers prospectively |
| Stored multi-expiry candles | **BLOCKED_BY_DATA_AVAILABILITY** | Production DB (`2026-12-15T19:17:30Z`) has `1` distinct `security_id` per series & `0` `contracts` rows | Capture >= 2 real expiries with `ContractRow` metadata |
| Contract identity integrity | **PASS** | Single authoritative resolver + fail-closed `evaluate_multi_expiry_readiness` | None on code branch |
| Shadow observations | **COLLECTING** | Production `shadow_decisions`: `1` `ABSTAINED`, `0` reconciled outcomes | Owner-approved Phase 9 prospective pilot |
| 60 IST sessions | **COLLECTING** | `1 / 60` in production (`59` deficit) | `59` more distinct IST observation sessions |
| 100 non-overlapping outcomes | **COLLECTING** | `0 / 100` in production (`100` deficit) | `100` non-overlapping reconciled outcomes |
| PostgreSQL 16 CI | **PASS** | `postgres16-validation` (5/5 passed on `5c9020f`, re-verified on Phase 8.5 push/PR) | None |
| Backend suite | **PASS** | `96 passed, 5 skipped` locally; full `backend-tests` in CI | None |
| Frontend build | **PASS** | `tsc -b && vite build` exited `0` | None |
| Safety invariants | **PASS** | `PAPER`, live disabled, auto-exec off, observer/collectors off, `0` orders | Maintain invariants |
