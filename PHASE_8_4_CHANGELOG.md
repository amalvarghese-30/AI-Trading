# PHASE 8.4 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Starting Commit:** `0c3aab295b619cff1261a76efe9ec97a2f2f8ddb`  
**Scope:** Phase 8.4 release-readiness audit, migration compatibility fix, disposable DB/backup/smoke rehearsals, and readiness documentation.

## Changes
1. `infra/migrations/versions/5d9e2c4a1f03_phase8_hypotheses_and_shadow_keys.py`
   - Wrapped `shadow_decisions` column additions, `uq_shd_decision_key` unique constraint, and corresponding downgrade drops in `with op.batch_alter_table("shadow_decisions") as batch_op:` so the migration executes cleanly on both SQLite and PostgreSQL.
2. `tests/integration/test_phase8_4_migration_and_smoke.py` (new)
   - Added `test_migration_fresh_upgrade_and_smoke`, `test_migration_phase7_upgrade_downgrade_reupgrade_and_sqlite_backup_restore`, and `test_shadow_readiness_threshold_boundaries_59_60_and_99_100`.
3. Phase 8.4 Reports (repository root):
   - `PHASE_8_4_RELEASE_READINESS_REPORT.md`
   - `PHASE_8_4_MIGRATION_COMPATIBILITY_REPORT.md`
   - `PHASE_8_4_BACKUP_RESTORE_REHEARSAL_REPORT.md`
   - `PHASE_8_4_MARKET_DATA_READINESS_REPORT.md`
   - `PHASE_8_4_RUNTIME_PREFLIGHT_REPORT.md`
   - `PHASE_8_4_DEPLOYMENT_AND_ROLLBACK_RUNBOOK.md`
   - `PHASE_8_4_CHANGELOG.md`

## Safety & Production Statement
- `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, `shadow_observer_enabled=false`.
- Production (`my-vps`) was inspected **read-only** (`alembic_version=4c8f1b3d9e02`, `commit=eced158`) and **remains completely untouched** (no deployment, no migration, no service restart, no collector activation).
- `main` and `phase-7/regime-intelligence-validation` remain untouched; Draft PR #1 remains `open` and unmerged.
