# PHASE 8.3 REGIME CONTRACT INTEGRITY REPORT

## Problem Fixed
`GET /api/research/regimes/current` previously called `load_latest_candles(instrument, timeframe, limit=250)` without resolving or filtering a verified `security_id`, allowing multiple stored expiries to mix inside a single regime calculation.

## Shared Contract Selection Policy
All three contract-aware endpoints/services now share `resolve_verified_security_id()` in `services/research/phase8_prospective.py`:
- `GET /api/research/regimes/current`
- `POST /api/research/shadow/record`
- `ProspectiveShadowObserver.observe_once()`

Rules enforced:
1. If `security_id` is supplied, it must exist in stored `MarketCandle` or `ContractRow` metadata for `(instrument, timeframe)` and not be a placeholder (`""`, `"unknown"`, `"none"`, `"null"`, `"placeholder"`). Otherwise HTTP `422` (`CONTRACT_UNVERIFIED`).
2. If omitted and exactly one verified contract exists, that contract is resolved deterministically (preserving single-contract caller compatibility).
3. If omitted and multiple contracts exist, the route fails closed with HTTP `422` (`CONTRACT_AMBIGUOUS`) without analysing any candles.
4. Candles are loaded via `load_latest_candles(instrument, timeframe, limit=250, security_id=sec_id, canonical_symbol=can_sym)` (closed bars only, descending SQL limit reversed to chronological ascending).
5. Before `analyze_regimes()` runs, every candle is asserted to have `c.security_id == sec_id`; any mismatch or missing ID fails closed with HTTP `422` (`CONTRACT_CONTAMINATION`).

## Verification Distinction
- **Local synthetic SQLite tests (`test_phase8_3_regime_contract_integrity.py`):** 8/8 passed.
- **GitHub Actions CI:** Executed on push and pull_request events on `phase-8/prospective-multiexpiry-validation`.
- **Production state:** Not deployed in Phase 8.3; real production historical expired-contract coverage remains limited to the single active contract (`576264`) documented in Phase 7/8.
