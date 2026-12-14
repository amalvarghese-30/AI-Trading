# PHASE 7 DATABASE RECONCILIATION REPORT

**Generated:** 2026-12-14T10:01:13Z  
**Authoritative Production Database:** `stillworks-trading-postgres-1` (`postgresql+psycopg`, host `postgres:5432`, database `stillworks_trading`, schema `public`)  
**Pre-Phase 6 Backup:** `/tmp/stillworks_pre_phase6_20261214.sql` (`996K`, restore-tested)

## 1. Store Inventory Matrix
| Store | Used By | Dialect | Current Revision | Candle Count | Date Range (UTC) | News Count | Research Job Count | Status |
|---|---|---|---|---:|---|---:|---:|---|
| `stillworks_trading` (`postgres:5432`) | `api` & `worker` | `postgresql+psycopg` | `3b7e9a2c4f01` | **9,002** | `2024-12-15` → `2026-12-14` | **147** | **4** | **AUTHORITATIVE** |
| `/opt/stillworks-ai-trading/var/stillworks.db` | Legacy (unused) | `sqlite` | `74` tables | `0` | `None` | `0` | `0` | **LEGACY_EMPTY (preserved)** |

## 2. API vs Worker Reconciliation
| Check | API (`stillworks-trading-api-1`) | Worker (`stillworks-trading-worker-1`) | Match? |
|---|---|---|---|
| Build SHA | `b55a395` | `b55a395` | **YES** |
| DB Dialect / Target | `postgresql+psycopg` / `postgres:5432` | `postgresql+psycopg` / `postgres:5432` | **YES** |
| Database / Schema | `stillworks_trading` / `public` | `stillworks_trading` / `public` | **YES** |
| Alembic Revision | `3b7e9a2c4f01 (head)` | `3b7e9a2c4f01 (head)` | **YES** |
| Candle Count Visible | `9,002` (`3625` / `3627` / `1235` / `515`) | `9,002` (`3625` / `3627` / `1235` / `515`) | **YES** |
| Options Snapshots | `2` (latest `2026-12-14T09:35:20Z`) | `2` (latest `2026-12-14T09:35:20Z`) | **YES** |

## 3. Reconciliation Conclusion
- No split-database condition exists in production.
- No legacy SQLite records are stranded (`SQLITE_CANDLES: []`, `SQLITE_NEWS: (0,)`, `SQLITE_RJOBS: (0,)`).
- Legacy SQLite file on host (`1.4M`) was left untouched.
