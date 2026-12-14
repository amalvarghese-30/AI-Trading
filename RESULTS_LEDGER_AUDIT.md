# Results Ledger & Database Persistence Audit

## 1. Issue Identified in Third Audit
- Prior to this audit, Postgres on `my-vps` (`stillworks-trading-postgres-1`) had 65 Alembic-migrated tables with `orders=0` and `llm_decisions=0` because `AppContainer` kept state strictly in memory.

## 2. Remediation (`packages/db/repository.py` + `apps/api/state.py` + `apps/api/main.py`)
- Implemented `AuditRepository` (`packages/db/repository.py`) persisting:
  - `job_runs` (`run_id`, `started_at`, `finished_at`, `status`, `detail` with `scan_meta` & `stage_statuses`)
  - `decision_packets` (`packet_id`, `market_snapshot_id`, `payload` including `news_snapshot_id`)
  - `llm_decisions` (`decision_id`, `packet_id`, `market_snapshot_id`, `payload`)
  - `risk_decisions` (`risk_decision_id`, `decision_id`, `verdict`, `sizing`, `context`)
  - `orders` (`client_order_id`, `risk_decision_id`, `status`, `origin`, `payload`)
- `AppContainer.create()` calls `repo.load_latest_state()` on boot to restore the latest scan, packet, decision, and orders across restarts.

## 3. Verification
- **Automated (`test_21_lineage_cost_equivalence_and_db_restart_persistence`)**: Verified SQLite persistence across two separate `create_app()` lifecycles (`run_id`, `decision_id`, and `client_order_id` preserved).
- **Live Postgres (`stillworks-trading-postgres-1` on `my-vps`)**: Verified `job_runs = 2`, `decision_packets = 2`, `llm_decisions = 2` persisted after live scans.
- **Backup**: `scripts/backup_db.ps1` exists in repo; Alembic schema is at head (`1e0eef8b37e8`).
