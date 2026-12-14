# PHASE 8.4 MARKET DATA READINESS REPORT

## Production Market-Data Inventory (Read-Only Inspection)
Read-only query against `stillworks-trading-postgres-1` (`market_candles` and `contracts`) at 2026-12-15 02:08 IST:

| Symbol | Timeframe | Bars | Distinct `security_id` | Earliest (`open_time` UTC) | Latest (`open_time` UTC) | Status |
|---|---|---|---|---|---|---|
| `CRUDEOIL` | `15m` | 3,625 | **1** | `2026-09-15 09:30:00+00` | `2026-12-14 09:00:00+00` | Single-expiry only |
| `CRUDEOIL` | `1h` | 1,235 | **1** | `2026-08-17 03:30:00+00` | `2026-12-14 07:30:00+00` | Single-expiry only |
| `CRUDEOIL` | `1d` | 515 | **1** | `2024-12-15 18:30:00+00` | `2026-12-10 18:30:00+00` | Single-expiry only |
| `CRUDEOILM` | `15m` | 3,627 | **1** | `2026-09-15 09:45:00+00` | `2026-12-14 09:00:00+00` | Single-expiry only |

- `contracts` table row count in production: **`0`**
- `shadow_decisions` in production: **`1`** (`ABSTAINED` Phase 7 pilot record)

## Multi-Expiry Readiness & Roll Policy Findings
- **Real Multi-Expiry Gate:** **`BLOCKED_BY_DATA_AVAILABILITY`** — only 1 distinct `security_id` exists per series; expired historical MCX contracts are not present in production storage.
- **Roll Policy (`cal-roll-3d-v1`):** Deterministic 3-day-before-expiry calendar roll verified algorithmically in synthetic tests; no OI-driven roll is implied while futures OI remains null/unavailable.
- **Shadow Readiness Thresholds:** Threshold boundary mechanics (`59/60` IST sessions and `99/100` non-overlapping outcomes) verified in `tests/integration/test_phase8_4_migration_and_smoke.py`; production remains `COLLECTING` (`0` non-overlapping outcomes).
- **ML / Strategy Status:** `NO_DEMONSTRATED_EDGE`; no promotion.
