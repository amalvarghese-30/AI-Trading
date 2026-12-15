# PHASE 8.5 MULTI-EXPIRY READINESS REPORT

## Deterministic Evaluator (`evaluate_multi_expiry_readiness`)
Implemented in `services/market_data/contract_calendar.py` and exposed read-only at `GET /api/research/datasets/{instrument}/{timeframe}/multi-expiry-readiness`.

### State Machine
1. `CONTRACT_IDENTITY_CONFLICT`: conflicting `canonical_symbol` values for a `security_id` across `MarketCandle` and `ContractRow`.
2. `BLOCKED_BY_DATA_AVAILABILITY`: fewer than 2 distinct **non-fixture** `security_id`s with closed candles (synthetic/fixture IDs are explicitly excluded).
3. `CONTRACT_METADATA_INCOMPLETE`: 2+ non-fixture candle contracts exist, but at least one lacks a persisted `ContractRow`.
4. `INSUFFICIENT_MULTI_EXPIRY_HISTORY`: 2+ contracts have metadata, but fewer than 2 meet minimum bar (`30`) and IST session (`2`) counts.
5. `READY_FOR_RESEARCH_VALIDATION`: 2+ verified non-fixture contracts pass all metadata, identity, and history checks.

### Production vs Test Evidence
- **Production (`2026-12-15T19:17:30Z`):** `1` distinct `security_id` per series and `0` `contracts` rows → **`BLOCKED_BY_DATA_AVAILABILITY`**.
- **Local Synthetic Tests (`test_phase8_5_market_data_readiness.py`):** Verified all 5 state transitions, fixture-only exclusion, placeholder exclusion, gap/duplicate counting, and zero-order safety.
