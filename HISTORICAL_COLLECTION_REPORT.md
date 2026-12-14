# Historical Collection Report

Verified live against `https://ai-trading.stillworks.in` (`CRUDEOIL`, `2026-12-14`):
- `15m` Backfill (`days_back=90`): `COMPLETED` — `499` closed candles inserted (`2026-12-01T18:15:00Z` -> `2026-12-14T07:45:00Z`).
- `1h` Backfill (`days_back=90`): `COMPLETED` — `499` closed candles inserted (`2026-10-27T04:30:00Z` -> `2026-12-14T06:30:00Z`).
- `1d` Backfill (`days_back=365`): `COMPLETED` — `499` closed candles inserted (`2025-01-07T18:30:00Z` -> `2026-12-10T18:30:00Z`).
- **Upstream API Limitation**: `https://mcx.stillworks.in/api/v1/history/candles/CRUDEOIL` currently caps responses at the latest `500` bars (`499` closed) for the active contract regardless of `start`/`end` window pagination. Missing older history is **not** fabricated; ongoing daily collection accumulates additional bars into `market_candles`.
