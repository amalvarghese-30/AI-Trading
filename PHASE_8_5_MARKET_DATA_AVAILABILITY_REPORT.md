# PHASE 8.5 MARKET-DATA AVAILABILITY REPORT

## Market-Data Path Audit (Source Code — Verified in Phase 8.5.1 / 8.5.2)
- **Client (`packages/integrations/mcx/client.py::McxClient`):**
  - `contracts_active()` → `GET /api/v1/contracts/active` (**SUPPORTED** per docs/schemas; returns active front-month `securityId`, `tradingSymbol`, `expiryDate`).
  - `contracts()` → delegates to `contracts_active()` and `instrument(sym)` (resolves active contracts only; **not** an all-expiry contract master; `/api/v1/contracts` is **ENDPOINT_NOT_IMPLEMENTED_BY_CLIENT**).
  - `contracts_expiries()` → `GET /api/v1/contracts/expiries` (returns expiry dates per root only; no per-expiry `securityId`).
  - `history_available(symbol)` → `GET /api/v1/history/available/{symbol}`.
  - `history_candles(symbol, ...)` → `GET /api/v1/history/candles/{symbol}`.
- **Canonical Provenance (`packages/schemas/enums.py`):**
  - `AUTHENTIC_DATA_MODES`: `LIVE_UPSTREAM`, `LOCAL_CAPTURE`.
  - Non-authentic modes: `RECORDED_FIXTURE` (`FixtureAdapter` / `mcx-fixture`), `SYNTHETIC_DEMO` (`SyntheticMarketDataAdapter` / `mcx-synthetic-demo`), `IMPORTED`, and missing/unknown/contradictory modes.
- **Contract Isolation:** `services/research/contract_identity.py` and `services/market_data/contract_calendar.py` enforce fail-closed identity and canonical provenance classification.

## Expired-Contract Availability Classification
- **Active contract history (`CRUDEOIL18DEC26FUT`):** `CONFIRMED_BY_DOCUMENTATION` (`HISTORICAL_PROVIDER_CAPABILITY_MATRIX.md`) & `OBSERVED_IN_STORED_DATA`.
- **Futures OI in REST candles/quotes:** `UNAVAILABLE` (`CONFIRMED_BY_DOCUMENTATION` — `null`).
- **Historical tick archive:** `UNAVAILABLE` (`CONFIRMED_BY_DOCUMENTATION` — `HTTP 501 HISTORICAL_TRADES_NOT_SUPPORTED`).
- **Historical expired options/futures backfill via current gateway:** `NOT_VERIFIED` / `TIMEOUT` (historical `2026-12-15T19:17Z` probe timed out; no live probe re-run in Phase 8.5.2).
- **DhanHQ alternative:** `NOT_VERIFIED` (`DOCUMENTED_BUT_UNTESTED`, `NOT_PURCHASED`).

## Production Stored Data Inventory (Historical Read-Only Snapshot, `2026-12-15T19:17:30Z`)
| Symbol | Timeframe | Bars | Distinct `security_id` | Distinct `canonical_symbol` | Missing ID Bars | Earliest UTC | Latest UTC |
|---|---|---|---|---|---|---|---|
| `CRUDEOIL` | `15m` | 3,688 | **1** | **1** | 0 | `2026-09-15T09:30:00Z` | `2026-12-15T09:45:00Z` |
| `CRUDEOIL` | `1h` | 1,235 | **1** | **1** | 0 | `2026-08-17T03:30:00Z` | `2026-12-14T07:30:00Z` |
| `CRUDEOIL` | `1d` | 515 | **1** | **1** | 0 | `2024-12-15T18:30:00Z` | `2026-12-10T18:30:00Z` |
| `CRUDEOILM` | `15m` | 3,627 | **1** | **1** | 0 | `2026-09-15T09:45:00Z` | `2026-12-14T09:00:00Z` |

- Provider/mode/status distribution: `angelone | LIVE_UPSTREAM | HISTORICAL | 9065`
- `contracts` table row count: **`0`**
- **Conclusion:** Multi-expiry generalisation remains **`BLOCKED_BY_DATA_AVAILABILITY`**.
