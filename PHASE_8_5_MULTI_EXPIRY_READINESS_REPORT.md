# PHASE 8.5 MULTI-EXPIRY READINESS REPORT

## Deterministic Evaluator (`evaluate_multi_expiry_readiness`)
Implemented in `services/market_data/contract_calendar.py` and exposed read-only at `GET /api/research/datasets/{instrument}/{timeframe}/multi-expiry-readiness`.

### Provenance & Authentic Gap Isolation (Updated in Phase 8.5.2 / 8.5.3)
- Only `AUTHENTIC_DATA_MODES` (`DataMode.LIVE_UPSTREAM`, `DataMode.LOCAL_CAPTURE` without contradictory fixture/synthetic provider) count toward `authentic_bars`, `real_bars`, `authentic_sessions_ist`, `real_sessions_ist`, `authentic_contracts`, and candle-derived `auth_canonicals`.
- `authentic_intraday_gap_bars` and `live_intraday_gap_bars` use an isolated `prev_auth_ts_by_stream` state updated **only** by `AUTHENTIC` rows, preventing contradictory/non-authentic rows from bridging authentic gaps.

### State Machine
1. `CONTRACT_IDENTITY_CONFLICT`: conflicting `canonical_symbol` values across `AUTHENTIC` `MarketCandle` rows and `ContractRow`.
2. `BLOCKED_BY_DATA_AVAILABILITY`: fewer than 2 distinct `AUTHENTIC` `security_id`s with closed candles.
3. `CONTRACT_METADATA_INCOMPLETE`: 2+ `AUTHENTIC` candle contracts exist, but at least one lacks a persisted `ContractRow`.
4. `INSUFFICIENT_MULTI_EXPIRY_HISTORY`: 2+ `AUTHENTIC` contracts have metadata, but fewer than 2 meet minimum authentic bar (`30`) and authentic IST session (`2`) counts.
5. `READY_FOR_RESEARCH_VALIDATION`: 2+ verified `AUTHENTIC` contracts pass all metadata, identity, and history checks.

### Production vs Test Evidence
- **Production (Historical Read-Only Snapshot, `2026-12-15T19:17:30Z`):** `1` distinct `security_id` per series and `0` `contracts` rows → **`BLOCKED_BY_DATA_AVAILABILITY`**.
- **Local Synthetic Tests (`test_phase8_5_3_authentic_gap_isolation.py`, `test_phase8_5_2_provenance_integrity.py`, `test_phase8_5_market_data_readiness.py`):** Verified all provenance classes, authentic gap isolation, state transitions, conflict isolation, and zero-order safety.
