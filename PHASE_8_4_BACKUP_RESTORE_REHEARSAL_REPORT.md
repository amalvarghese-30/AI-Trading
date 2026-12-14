# PHASE 8.4 BACKUP & RESTORE REHEARSAL REPORT

## Disposable SQLite Rehearsal (Automated)
- **Test:** `tests/integration/test_phase8_4_migration_and_smoke.py::test_migration_phase7_upgrade_downgrade_reupgrade_and_sqlite_backup_restore`
- **Engine:** SQLite (Python `sqlite3` / SQLAlchemy)
- **Method:** Created disposable Phase 7 database (`4c8f1b3d9e02`), seeded synthetic `contracts`, `market_candles`, and legacy null-ID `shadow_decisions` (`shd_legacy_1`), copied to `p7_backup.db`, restored to `p7_restored.db`, and compared row counts + SHA-256 checksums across `market_candles`, `contracts`, and `shadow_decisions`.
- **Result:** **PASS** (identical row counts and SHA-256 checksums; legacy null-ID row preserved intact).

## PostgreSQL `pg_dump` / `pg_restore` Rehearsal
- **Status:** **`NOT_VERIFIED`** locally.
- **Reason:** Neither `pg_dump`/`pg_restore` binaries nor a local Docker Linux PostgreSQL 16 container were available on the local Windows host. Per Phase 8.4 rules, a SQLite copy is **not** substituted as proof of PostgreSQL backup/restore.
- **Required before production release:** Execute `pg_dump -Fc` from `stillworks-trading-postgres-1` (or a staging clone) and verify `pg_restore` into a disposable PostgreSQL 16 database with row-count and checksum parity.
