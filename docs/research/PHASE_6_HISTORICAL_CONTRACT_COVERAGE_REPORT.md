# PHASE 6 HISTORICAL CONTRACT COVERAGE REPORT

## 1. Root Cause of the 730-Day vs 361-Day Daily-History Shortfall
1. **Live Gateway Probe:** Direct probe of `https://mcx.stillworks.in/api/v1/history/candles/CRUDEOIL?timeframe=1d` confirmed that the upstream gateway **does** return multi-year daily history:
   - `2024-12-14 .. 2025-12-14`: `257` daily bars (`2024-12-15` → `2025-12-11`)
   - `2025-12-14 .. 2026-12-14`: `259` daily bars (`2025-12-14` → `2026-12-13`)
2. **Actual Bug:** `POST /api/history/backfill` in `apps/api/main.py` previously clamped `days_back` to `365` (`min(max(days_back, 1), 365)`), silently truncating `days_back=730` to `365` days.
3. **Fix & Verification:** Updated `apps/api/main.py` to allow `days_back` up to `1825` days for `1d` (while keeping intraday bounded at `365` days) and added `gap_taxonomy` (`COMPLETE_FOR_REQUESTED_RANGE`, `PARTIAL_PROVIDER_RETENTION`, `PARTIAL_VALIDATION_REJECTED`, `PARTIAL_UNKNOWN`) to `services/market_data/backfill.py`.

## 2. Live PostgreSQL Coverage (`GET /api/history/coverage`)
| Instrument | Timeframe | Valid Closed Bars | Actual Start (UTC) | Actual End (UTC) | Calendar Span | Readiness Tier |
|------------|-----------|------------------:|--------------------|------------------|--------------:|----------------|
| `CRUDEOIL` | `15m` | **3,625** | `2026-09-15T09:30:00Z` | `2026-12-14T09:00:00Z` | `90.0d` | `WALK_FORWARD_RESEARCH` |
| `CRUDEOILM` | `15m` | **3,627** | `2026-09-15T09:45:00Z` | `2026-12-14T09:00:00Z` | `90.0d` | `WALK_FORWARD_RESEARCH` |
| `CRUDEOIL` | `1h` | **1,235** | `2026-08-17T03:30:00Z` | `2026-12-14T07:30:00Z` | `119.2d` | `INITIAL_EXPLORATION` |
| `CRUDEOIL` | `1d` | **515** | `2024-12-15T18:30:00Z` | `2026-12-10T18:30:00Z` | `725.0d` | `INITIAL_EXPLORATION` |
