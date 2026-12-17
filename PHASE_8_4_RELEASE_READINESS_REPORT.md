# PHASE 8.4 RELEASE READINESS REPORT

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Base Branch:** `phase-7/regime-intelligence-validation` (`7f35c58f04d984722cea641eea8150fce7ec1e6f`)  
**Main Branch:** `b55a395b41edc1e961cb29aab8e94bd4a3094660` (untouched)  
**Draft PR #1:** https://github.com/amalvarghese-30/AI-Trading/pull/1 (`open`, `draft: true`, `merged: false`)  
**Overall Phase 8.4 Result:** **`BLOCKED`** (for full Phase 8 multi-expiry validation & production rollout; code/CI gates pass for PR integration review only — **NO AUTHORIZATION TO DEPLOY**)

---

## Executive Summary
Phase 8.4 audited the complete diff from `phase-7/regime-intelligence-validation` (`7f35c58`) through Phase 8.3.1 (`0c3aab2`), rehearsed Alembic migrations and backup/restore in disposable SQLite databases, inspected the live production state in read-only mode, and verified all trading-safety invariants.

- **One migration defect was found and fixed during rehearsal:** `infra/migrations/versions/5d9e2c4a1f03_phase8_hypotheses_and_shadow_keys.py` previously called `op.create_unique_constraint` / `op.drop_constraint` outside `op.batch_alter_table("shadow_decisions")`, which failed on SQLite (`NotImplementedError`). Wrapping it in `batch_alter_table` fixed SQLite compatibility while preserving PostgreSQL behavior, verified by new automated tests in `tests/integration/test_phase8_4_migration_and_smoke.py`.
- **Mandatory data & PostgreSQL rehearsal gates remain open:**
  1. **Real multi-expiry data (`BLOCKED_BY_DATA_AVAILABILITY`):** Read-only inspection of production PostgreSQL confirmed `COUNT(DISTINCT security_id) = 1` across all 4 `(symbol, timeframe)` series.
  2. **Shadow evidence (`COLLECTING`):** Production `shadow_decisions` has `1` `ABSTAINED` row and `0` non-overlapping reconciled outcomes (thresholds: `60` IST sessions, `100` non-overlapping outcomes).
  3. **PostgreSQL compatibility & `pg_dump`/`pg_restore` rehearsal (`NOT_VERIFIED`):** Local Docker Linux engine and PostgreSQL client tools are unavailable on this host; rehearsal ran on disposable SQLite only.

## Branch Audit Table (Workstream A)

| Severity | Component / File | Finding & Evidence | Impact | Action |
|---|---|---|---|---|
| **HIGH (Fixed in 8.4)** | `infra/migrations/versions/5d9e2c4a1f03_phase8_hypotheses_and_shadow_keys.py` | `create_unique_constraint` / `drop_constraint` outside `batch_alter_table` failed on SQLite | Blocked clean/Phase-7 SQLite migration rehearsal | Fixed with `op.batch_alter_table("shadow_decisions")` + regression tests |
| **MEDIUM** | `infra/migrations/env.py` (`run_migrations_online`) | Uses `get_settings().database_url` directly, ignoring `alembic.ini` `sqlalchemy.url` | Operators must set `DATABASE_URL` env var before running `alembic` | Documented in Migration & Deployment reports |
| **BLOCKER (External Data)** | Production `market_candles` & MCX gateway | Only `1` distinct `security_id` (`COUNT(DISTINCT security_id)=1`); `contracts` table has `0` rows | Multi-expiry generalisation cannot be validated on real data | Maintained `BLOCKED_BY_DATA_AVAILABILITY` |
| **INFO** | `services/research/contract_identity.py`, `phase7_validation.py`, `phase8_prospective.py`, `apps/api/main.py` | Single authoritative resolver, fail-closed `CONTRACT_AMBIGUOUS`/`UNVERIFIED_CONTRACT_ID`/`CANONICAL_CONFLICT`, zero broker/order calls | Safety and contract-isolation invariants verified | No change needed |

## Release Gate Table

| Gate | Status | Evidence |
|---|---|---|
| Branch integrity | **PASS** | `phase-8/prospective-multiexpiry-validation` based on `7f35c58`; `main` & PR #1 untouched (`open`, `draft`) |
| Source audit | **PASS** | Full diff audited; SQLite `batch_alter_table` defect fixed & tested; zero broker/order paths |
| Backend CI | **PASS** | Verified on final pushed commit SHA (push + pull_request `backend-tests`) |
| Frontend CI | **PASS** | Verified on final pushed commit SHA (push + pull_request `frontend-build`) |
| Local test suite | **PASS** | `.\.venv\Scripts\pytest.exe -v` → **90 passed, 0 failed** |
| Migration chain | **PASS** | Single head `5d9e2c4a1f03`, linear chain `1e0eef8b37e8 -> ... -> 5d9e2c4a1f03` |
| Fresh DB upgrade | **PASS** | Verified on disposable SQLite (`base -> 5d9e2c4a1f03` + app smoke check) |
| Phase 7 upgrade | **PASS** | Verified on disposable SQLite (`4c8f1b3d9e02 -> 5d9e2c4a1f03`, legacy null-ID row preserved) |
| Restore rehearsal | **NOT_VERIFIED** | Disposable SQLite copy/checksum verified; PostgreSQL `pg_dump`/`pg_restore` `NOT_VERIFIED` locally |
| PostgreSQL compatibility | **NOT_VERIFIED** | Local Docker Linux engine unavailable; PostgreSQL DDL execution not exercised locally |
| Contract identity | **PASS** | Authoritative DB-backed verification across writer, reader, diagnostics, reconciliation |
| Real multi-expiry data | **BLOCKED_BY_DATA_AVAILABILITY** | Live read-only production DB has `1` distinct `security_id` across all series |
| Shadow evidence | **COLLECTING** | Threshold mechanics (59/60, 99/100) verified in tests; production has `1` `ABSTAINED` row |
| Runtime inventory | **PASS** | API, worker, PostgreSQL 16, Redis 7, dashboard, env vars, and VPS state documented read-only |
| Rollback runbook | **PASS** | Code rollback, schema downgrade caveats, and DB restore sequence documented (rehearsal-only) |
| Safety invariants | **PASS** | `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, `shadow_observer_enabled=false`, 0 orders |

## Non-Authorization Notice
This report is a **release-readiness assessment only** and **does not authorize production deployment, Alembic migration, or collector/observer activation**.
