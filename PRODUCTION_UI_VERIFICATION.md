# Production UI & Live Behavior Verification Report

Verified against `https://ai-trading.stillworks.in` (`index-DqoJVpjw.js`, `200 OK`):

1. **Unique Scans & No Stale Overwrites**:
   - Scan 1: `run_01M9SQZ30GY35T6GH2MSHSZQH4` | `Decision = NO_TRADE` | `Risk = NOT_EVALUATED`
   - Scan 2: `run_01M9SQZ7RCC0VD9JD8ZCFQBZZQ` | `Decision = NO_TRADE` | `Risk = NOT_EVALUATED`
   - `GET /api/decisions/latest` matched Scan 2 (`run_01M9SQZ7RCC0VD9JD8ZCFQBZZQ`).
   - `App.tsx` enforces `runSeqRef` monotonic sequence guard, renders `scan.run_id`, `scan.execution_status`, `scan.market_snapshot_id`, `scan.news_snapshot_id`, and displays `NOT_EVALUATED` (never `PASS`) when `decision == NO_TRADE`.
   - Failed scans set `flowState="FAILED"` and render the error banner without showing `COMPLETED`.
2. **Options Chain (`CRUDEOIL`)**:
   - `GET /api/market/options/CRUDEOIL` -> `200 OK`, `50` live CE/PE legs, `data_status="LIVE"`, `underlying_ltp=7164.0`.
3. **Agents & News**:
   - `ag_16=BULLISH`, `ag_17=BULLISH`, `ag_18=NEUTRAL` (scoped independently), `abstained_count=0`.
4. **ML & Quant Lab**:
   - `ML_STATUS = NO_DEMONSTRATED_EDGE` (`acc=0.5172`, `auc=0.4649`, `brier=0.2682`).
   - Quant Lab shows diagnostic funnel (`200 -> 199 -> 195 -> 195 -> 194 -> 96 -> 96`), cost schedule `mcx-crude-2026-v1`, and collapsible raw JSON diagnostics.
