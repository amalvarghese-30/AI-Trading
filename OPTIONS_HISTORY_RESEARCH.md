# Options History Research Report

- **Live Snapshot Collector (`POST /api/options/snapshot`)**: Persisted live snapshot `osnap_01M9SSAM547Z0ZHC32HFCZA03V` (`root="CRUDEOIL"`, `expiry="2026-12-16"`, `50` CE/PE legs, observed `iv_skew` when both ATM CE & PE IV are present) into `options_chain_snapshots`.
- **Historical Limitation**: Upstream `mcx.stillworks.in` provides current option-chain snapshots only and cannot backfill historical option chains. Missing historical periods are never fabricated; future snapshots accumulate forward via `options_chain_snapshots`.
