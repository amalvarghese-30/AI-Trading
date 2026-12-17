# PHASE 8.4.1 POSTGRESQL 16 BACKUP & RESTORE REPORT

## Scope & Method (`test_postgres16_scenario_d_custom_dump_and_restore`)
Exercises native PostgreSQL 16 `pg_dump` and `pg_restore` against disposable PostgreSQL 16 databases in CI (`postgres:16-alpine` + `postgresql-client-16`):

1. **Source DB:** Disposable PostgreSQL 16 database upgraded to `5d9e2c4a1f03` and seeded with synthetic `contracts`, `market_candles` (tz-aware UTC timestamps), `shadow_decisions` (both legacy NULL-ID row `shd_legacy_null` and verified Phase 8 row `shd_p8_verified`), and `hypothesis_registry` (with JSON `params_json`).
2. **Dump Creation:** `pg_dump -Fc -f <dump_file> <libpq_source_url>` (non-empty binary custom-format archive).
3. **Archive Inspection:** `pg_restore --list <dump_file>` verified to contain `shadow_decisions` and `hypothesis_registry`.
4. **Restore Target:** Separate empty disposable PostgreSQL 16 database restored via `pg_restore --no-owner --no-privileges --clean --if-exists -d <libpq_target_url> <dump_file>`.
5. **Logical Checksum Verification:** Deterministic ordered SHA-256 digests (`_logical_table_checksum`) compared across all 4 tables, verifying exact parity of `alembic_version` (`5d9e2c4a1f03`), tz-aware timestamps, JSON payloads, and legacy NULL-ID preservation.
6. **Cleanup:** `finally` block terminates backend connections to the disposable databases and executes `DROP DATABASE IF EXISTS`.

## Production Statement
No production database was dumped, restored, or modified. Historical Phase 8.4 read-only production observations remain unchanged.
