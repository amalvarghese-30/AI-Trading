# Historical Provider Capability Matrix

| Capability | `mcx.stillworks.in` (Angel One SmartAPI) | DhanHQ (`api.dhan.co/v2`) |
|---|---|---|
| **Official Docs** | `https://smartapi.angelbroking.com/docs/Historical` | `https://dhanhq.co/docs/v1/historical-data/` |
| **Status** | `VERIFIED` (Active gateway) | `DOCUMENTED_BUT_UNTESTED` (No account configured) |
| **MCX Instruments** | `CRUDEOIL`, `CRUDEOILM` (`FUTCOM`, `OPTCOM`) — `VERIFIED` | `MCX_COMM` / `FUTCOM` — `DOCUMENTED_BUT_UNTESTED` |
| **Supported Intervals** | `1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `1h`, `1d` — `VERIFIED` | `1m`, `5m`, `15m`, `25m`, `60m`, `1d` — `DOCUMENTED_BUT_UNTESTED` |
| **Max Window / Request** | `30d` (`1m`), `up to 400d` (`1h`), `up to 2000d` (`1d`), `500`–`5000` bars/req — `VERIFIED` | Rolling 90d intraday chunks; daily multi-year — `DOCUMENTED_BUT_UNTESTED` |
| **Query Semantics** | `from` & `to` ISO timestamps + `useCache=false` — `VERIFIED` (`2026-11-16`..`2026-11-25` returned `448` bars) | `securityId`, `exchangeSegment`, `fromDate`, `toDate` — `DOCUMENTED_BUT_UNTESTED` |
| **Contract-Specific** | Yes (`CRUDEOIL18DEC26FUT`) — `VERIFIED` | Yes — `DOCUMENTED_BUT_UNTESTED` |
| **Futures OI** | `null` in REST candles/quotes — `VERIFIED` (`NOT_AVAILABLE`) | Documented in intraday/daily — `DOCUMENTED_BUT_UNTESTED` |
| **Options History** | Current snapshot only; historical backfill `NOT_AVAILABLE` | Rolling/expired options via separate API — `DOCUMENTED_BUT_UNTESTED` |
| **Tick Archive** | `HTTP 501 HISTORICAL_TRADES_NOT_SUPPORTED` — `NOT_AVAILABLE` | Not in standard REST — `NOT_AVAILABLE` |
| **Rate Limits** | `3 req/s`, `180 req/min` (Angel One SmartAPI) — `VERIFIED` | Per-plan DhanHQ limits — `DOCUMENTED_BUT_UNTESTED` |
| **Subscription Cost** | Existing SmartAPI account (`₹0` extra) | Requires paid DhanHQ Data API subscription (`NOT_PURCHASED`) |
