# HISTORICAL DATA SOURCE RECONCILIATION — PHASE 5

**Date:** 2026-12-14  
**Authoritative Gateway:** `https://mcx.stillworks.in` (`Angel One SmartAPI` adapter)

## 1. Source Precedence Policy
- **Primary Intraday & Daily Candles:** `mcx.stillworks.in` (`/api/v1/history/candles/:symbol` with `from`, `to`, `useCache=false`).
- **Live Tick Stream:** `wss://mcx.stillworks.in/ws/v1/market` (`DataStatus.LIVE` when fresh, `DataMode.LOCAL_CAPTURE` when stored locally by `TickRecorder`).
- **Prospective Options Chains:** `https://mcx.stillworks.in/api/v1/options/chain/:root` (`OptionsSnapshotCollector`).
- **Disallowed Behaviour:** No OHLC averaging across providers, no synthetic gap filling, no retroactive options fabrication, and no labelling options aggregate OI as futures OI.

## 2. Observed Discrepancies & Resolutions
| Item | Observation | Resolution |
|------|-------------|------------|
| 500-Bar Cap | `McxClient.history_candles` previously sent `start`/`end` query params while `mcx.stillworks.in` (`tickwire-project/src/routes/history.js`) only parses `from`, `to`, and `useCache`. | Updated `packages/integrations/mcx/client.py` to send `from`, `to`, and `useCache=false`. Verified multi-window retrieval (`3,625` 15m `CRUDEOIL` bars across 90 days). |
| Futures OI Nulls | Upstream SmartAPI quote/history endpoints occasionally omit or return `null` for futures OI. | Preserved as `None` in `MarketQuote`/`Candle`; never zero-filled or substituted with options OI. |
| Invalid / Unclosed Candles | Backfill received 1 invalid/unclosed bar per multi-window run (`invalid_records=1`). | Strict OHLC + future-timestamp validation in `services/market_data/backfill.py` rejected invalid bars without inserting them. |
| Retention Boundary | `CRUDEOILM 15m` 90-day request returned history starting `2026-10-15` (60-day boundary). | `HistoricalBackfillService.run_backfill` detects 3 consecutive empty windows and marks job `PARTIAL` with explicit retention boundary note. |
