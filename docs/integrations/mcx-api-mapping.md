# MCX API Mapping

Primary Market Data Service: `https://mcx.stillworks.in` (REST) | `wss://mcx.stillworks.in/ws/v1/market` (WebSocket).
Authentication: `x-api-key: ${MCX_INTERNAL_API_KEY}` or `Authorization: Bearer ${MCX_INTERNAL_API_KEY}` (server-side only).

| Upstream Endpoint | Internal Consumer | Notes |
|---|---|---|
| `GET /api/v1/health` | `McxClient.health()` | Public liveness probe; no auth required |
| `GET /api/v1/status` | `McxClient.status()` | Session clock, WS state, validation counters |
| `GET /api/v1/provider` | `ProviderCapabilityRegistry` | Active provider capabilities (`angelone` or `dhanhq`) |
| `GET /api/v1/provider/connection` | `ProviderCapabilityRegistry` | Upstream auth & WS state |
| `GET /api/v1/instruments` | `ContractResolver` | `CRUDEOIL` (100 BBL) & `CRUDEOILM` (10 BBL), tick ₹1.00 |
| `GET /api/v1/contracts/active` | `ContractResolver` | Dynamic front-month securityId & expiry resolution |
| `GET /api/v1/contracts/expiries` | `ContractResolver` | Active expiry calendar |
| `GET /api/v1/market/quote/:symbol` | `MarketDataService` | Live/Stale quote with `dataStatus` |
| `GET /api/v1/market/ticker/:symbol` | `MarketDataService` | Ticker snapshot |
| `GET /api/v1/market/depth/:symbol` | `MarketDataService` | 5-level MCX_COMM order book |
| `GET /api/v1/market/ohlc/:symbol` | `MarketDataService` | Current session OHLC |
| `GET /api/v1/history/candles/:symbol` | `MarketDataService` | Historical OHLCV (`1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `1h`, `1d`) |
| `GET /api/v1/history/available/:symbol` | `ProviderCapabilityRegistry` | Runtime-verified supported intervals |
| `GET /api/v1/history/trades/:symbol` | `McxClient` | Documented unsupported (`501`); never fabricated |
| `GET /api/v1/indicators/*` | `McxClient` | Upstream RSI, EMA, MACD, ATR (cross-checked locally) |
| `GET /api/v1/options/*` | `McxClient` | Expiries, contracts, Black-76 option chain, orderbook |
| `WS /ws/v1/market` | `McxWebSocketClient` | Real-time subscribe/heartbeat/reconnect |
