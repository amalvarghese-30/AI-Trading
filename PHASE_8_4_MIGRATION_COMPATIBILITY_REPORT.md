# PHASE 8.4 MIGRATION COMPATIBILITY REPORT

## Migration Chain Inspection
- **Alembic Head:** `5d9e2c4a1f03` (single head, no cycles or missing parents)
- **Linear Chain:**
  `<base> -> 1e0eef8b37e8 -> 2a1c4f9d8b10 -> 3b7e9a2c4f01 -> 4c8f1b3d9e02 (Phase 7) -> 5d9e2c4a1f03 (Phase 8)`
- **Production Read-Only State (`my-vps`):** `alembic_version = 4c8f1b3d9e02` (untouched).

## Defect Discovered & Fixed in Rehearsal
- `infra/migrations/versions/5d9e2c4a1f03_phase8_hypotheses_and_shadow_keys.py` previously called `op.create_unique_constraint` / `op.drop_constraint` directly, which failed on SQLite with `NotImplementedError`.
- Fixed by wrapping `shadow_decisions` column additions, unique constraint `uq_shd_decision_key`, and their downgrade drops inside `with op.batch_alter_table("shadow_decisions") as batch_op:`.

## Disposable Database Rehearsal Results (SQLite)
Automated in `tests/integration/test_phase8_4_migration_and_smoke.py`:
1. **Scenario 1 — Fresh DB (`base -> 5d9e2c4a1f03`):** **PASS**. Creates all tables including `hypothesis_registry` and adds `decision_key`, `security_id`, `overlap_group_id` on `shadow_decisions`. App smoke check passes with `0` `OrderRow`s.
2. **Scenario 2 — Phase 7 Upgrade (`4c8f1b3d9e02 -> 5d9e2c4a1f03`):** **PASS**. Seeded synthetic `contracts`, `market_candles`, and a legacy null-ID `shadow_decisions` row (`shd_legacy_1`) survived with `security_id=None`, `decision_key=None`, `status='OPEN'`.
3. **Scenario 3 — Downgrade & Re-upgrade (`5d9e2c4a1f03 -> 4c8f1b3d9e02 -> 5d9e2c4a1f03`):** **PASS**.
   - **Data-loss caveat:** Downgrading `5d9e2c4a1f03 -> 4c8f1b3d9e02` **drops `hypothesis_registry` and columns `decision_key`, `security_id`, `overlap_group_id`**, permanently destroying any Phase 8 hypothesis/contract-key data written after upgrade. Never use `alembic downgrade` as a production rollback substitute for a verified database backup restore.

## PostgreSQL Compatibility Status
- **Status:** **`NOT_VERIFIED`** locally (Docker Desktop Linux daemon not running; `psql` not installed locally).
- **Schema review:** `5d9e2c4a1f03` uses additive nullable columns (`nullable=True`) and `CREATE TABLE hypothesis_registry`, which avoid full-table rewrites on PostgreSQL 16; `uq_shd_decision_key` permits multiple `NULL` `decision_key` rows in PostgreSQL. Staging/pre-release PostgreSQL rehearsal is required before any owner-approved production migration.
- **Note on `env.py`:** `infra/migrations/env.py` reads `DATABASE_URL` via `get_settings()`, ignoring `alembic.ini` `sqlalchemy.url` during online runs.
