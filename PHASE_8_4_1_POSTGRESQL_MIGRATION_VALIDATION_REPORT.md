# PHASE 8.4.1 POSTGRESQL 16 MIGRATION VALIDATION REPORT

## Environment Separation
1. **Local Windows Host:** Docker Desktop Linux engine and PostgreSQL client binaries are not available locally; local `pytest -v` ran **90 passed, 5 skipped** (skipping `tests/integration/postgres` when `TEST_POSTGRES_URL` is unset).
2. **GitHub Actions `postgres16-validation` CI Job:** Provisions `postgres:16-alpine` service container with `postgresql-client-16` and sets `REQUIRE_POSTGRES_TESTS=1` so any missing binary, missing URL, or connection failure causes an explicit CI failure.
3. **SQLite Historical Evidence (Phase 8.4):** 90 passing tests including disposable SQLite migration rehearsal (`<base> -> 5d9e2c4a1f03`).
4. **Production Observations (Historical Phase 8.4 Read-Only):** `alembic_version=4c8f1b3d9e02` on `stillworks-trading-postgres-1`; not re-checked or modified in Phase 8.4.1.

## Scenarios Validated in `tests/integration/postgres/test_postgres16_migrations_and_restore.py`
- **Scenario A (Fresh Upgrade):** `<base> -> 5d9e2c4a1f03` on empty disposable PostgreSQL 16 DB; verifies `alembic_version`, `hypothesis_registry` PK & `ix_hyp_family_created` index, `shadow_decisions` nullable Phase 8 columns + `uq_shd_decision_key`, and read-only app smoke endpoints with `0` `OrderRow`s.
- **Scenario B (Phase 7 Upgrade):** `4c8f1b3d9e02 -> 5d9e2c4a1f03` preserving synthetic `contracts`, `market_candles`, and legacy NULL-ID `shadow_decisions` (`shd_legacy_null` remains `security_id=None, status='OPEN'`), and verifying PostgreSQL unique-index semantics (multiple `NULL` `decision_key` allowed; duplicate non-`NULL` `decision_key` raises `IntegrityError`).
- **Scenario C (Downgrade & Re-upgrade):** `5d9e2c4a1f03 -> 4c8f1b3d9e02 -> 5d9e2c4a1f03` on disposable PostgreSQL 16 DB, explicitly asserting downgrade drops `hypothesis_registry` and Phase 8 columns (destructive to Phase 8 data).
- **Scenario E (Connection Override):** Proves `infra/migrations/env.py` + `get_settings.cache_clear()` targets the intended disposable PostgreSQL DB and never a stale cached URL.
