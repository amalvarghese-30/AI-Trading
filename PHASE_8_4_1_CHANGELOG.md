# PHASE 8.4.1 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Starting Commit:** `e47adc69b4377fe9640c695771c874543f93b02f`  
**Scope:** Real PostgreSQL 16 migration, custom-format `pg_dump`/`pg_restore`, and connection-override validation via GitHub Actions `postgres:16-alpine` service.

## Changed Files
1. `.github/workflows/ci.yml`
   - Added `postgres16-validation` job running `postgres:16-alpine` service container, `postgresql-client-16` (`pg_dump`, `pg_restore`, `psql`), `pip install -e ".[dev,postgres]"`, and mandatory `pytest -v tests/integration/postgres` with `REQUIRE_POSTGRES_TESTS=1` (never silently skips).
   - Preserved `backend-tests` and `frontend-build` jobs intact.
2. `infra/migrations/env.py`
   - Updated `run_migrations_online()` to honor explicit `sqlalchemy.url` overrides (consistent with `run_migrations_offline()`) alongside `get_settings()` / `DATABASE_URL` env overrides.
3. `tests/integration/postgres/test_postgres16_migrations_and_restore.py` (new)
   - Scenario A: Fresh PostgreSQL 16 DB upgrade (`<base> -> 5d9e2c4a1f03`), schema/constraint inspection, and app smoke checks (`OrderRow == 0`).
   - Scenario B: Phase 7 (`4c8f1b3d9e02`) to Phase 8 (`5d9e2c4a1f03`) upgrade preserving synthetic Phase 7 rows and legacy NULL `security_id` row, plus `uq_shd_decision_key` NULL-permissive & duplicate-rejection checks.
   - Scenario C: Destructive downgrade (`5d9e2c4a1f03 -> 4c8f1b3d9e02`) & re-upgrade on disposable PostgreSQL 16 DB.
   - Scenario D: `pg_dump -Fc` -> `pg_restore --list` -> `pg_restore --no-owner --no-privileges --clean --if-exists` between disposable PostgreSQL 16 databases with ordered logical SHA-256 checksum verification.
   - Scenario E: Regression test proving Alembic targets `DATABASE_URL` / disposable DB rather than a stale cached `get_settings()` URL.
4. Phase 8.4.1 Reports:
   - `PHASE_8_4_1_CHANGELOG.md`
   - `PHASE_8_4_1_POSTGRESQL_MIGRATION_VALIDATION_REPORT.md`
   - `PHASE_8_4_1_POSTGRESQL_BACKUP_RESTORE_REPORT.md`
   - `PHASE_8_4_1_CI_EVIDENCE.md`

## Unchanged Safety & Blocker State
- `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, `shadow_observer_enabled=false`.
- Production untouched (`NOT_PERFORMED`); `main` and `phase-7/regime-intelligence-validation` untouched; Draft PR #1 open and unmerged.
- Real multi-expiry data remains `BLOCKED_BY_DATA_AVAILABILITY`; shadow evidence remains `COLLECTING`; ML status remains `NO_DEMONSTRATED_EDGE`.
