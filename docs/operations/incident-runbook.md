# Incident Runbook

## 1. Stale or Disconnected MCX Feed
- **Symptom**: `dataStatus` is `STALE` or `UNAVAILABLE`; Risk Engine blocks proposals.
- **Action**: Check `/api/operations/health` and upstream `GET https://mcx.stillworks.in/api/v1/provider/connection`. Do NOT override `dataStatus` checks.

## 2. Emergency Kill Switch
- **Action**: Trigger `POST /api/risk/kill-switch` (Owner role) or set `KILL_SWITCH_ENABLED=true` and restart API/worker. All new entries are immediately blocked.

## 3. LLM Provider Failure / Malformed Output
- **Symptom**: Orchestrator logs timeout, 429/503, or schema validation error.
- **Action**: System automatically falls back to `NO_TRADE`. Inspect `llm_decisions` audit table; verify `LLM_BASE_URL` and `LLM_MAX_COST_USD`.

## 4. Database Backup & Restore
- Run `scripts/backup_db.ps1` (or `pg_dump` for PostgreSQL) before any migration.
