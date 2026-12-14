# MCX Crude Oil INR Market Data Service — API Integration Specification
Hosted Production Base URL: https://mcx.stillworks.in  |  WebSocket Stream: wss://mcx.stillworks.in/ws/v1/market  |  Active Provider: Angel One SmartAPI (₹0/month, DATA_PROVIDER=angelone)  |  TickWire: 0.8.0 (mcx-angelone)
# Integration Quickstart (For Downstream Repos / Antigravity)
Feed this document directly into your quantitative trading or AI research repository. All market-data endpoints are hosted live at https://mcx.stillworks.in (REST) and wss://mcx.stillworks.in/ws/v1/market (WebSocket). Pass INTERNAL_API_KEY via x-api-key or Authorization: Bearer <INTERNAL_API_KEY> (never commit or hardcode the key in source code).
## Safety & Trading Guardrails for Consumers
Always check dataStatus === "LIVE" before executing trades or computing live signals. If dataStatus is STALE or UNAVAILABLE, halt order placement.
Always inspect instrument.expiry and instrument.securityId from /api/v1/contracts/active or the quote payload (CRUDEOIL = 100 BBL/lot, CRUDEOILM = 10 BBL/lot, tick = ₹1.00/barrel).
Supported historical candle intervals on the active Angel One provider (DATA_PROVIDER=angelone): 1m, 3m, 5m, 10m, 15m, 30m, 1h, 1d. Unsupported intervals return HTTP 501.
MCX trading hours: Monday–Friday 09:00–23:30 IST (US DST) or 09:00–23:55 IST (US Standard Time).
Personal quantitative research and personal algorithmic execution only; never redistribute raw MCX quotes publicly.
## Node.js / TypeScript Integration Example

| const BASE_URL = process.env.MCX_API_BASE_URL || 'https://mcx.stillworks.in'; / const API_KEY = process.env.MCX_INTERNAL_API_KEY; /  / export async function getLiveCrudeQuote(symbol = 'CRUDEOIL') { /   const res = await fetch(`${BASE_URL}/api/v1/market/quote/${encodeURIComponent(symbol)}`, { /     headers: { 'x-api-key': API_KEY, Accept: 'application/json' }, /   }); /   if (!res.ok) throw new Error(`MCX API HTTP ${res.status}`); /   const quote = await res.json(); /   if (quote.dataStatus !== 'LIVE') { /     throw new Error(`Quote not live: ${quote.dataStatus}`); /   } /   return quote; / } /  / export async function getCandles(symbol = 'CRUDEOIL', timeframe = '15m', limit = 100) { /   const url = `${BASE_URL}/api/v1/history/candles/${encodeURIComponent(symbol)}?timeframe=${timeframe}&limit=${limit}`; /   const res = await fetch(url, { headers: { 'x-api-key': API_KEY } }); /   if (!res.ok) throw new Error(`MCX History HTTP ${res.status}`); /   return res.json(); / } |

## Python Integration Example (REST + WebSocket)

| import os, json, requests / import websockets, asyncio /  / BASE_URL = os.getenv('MCX_API_BASE_URL', 'https://mcx.stillworks.in') / API_KEY = os.environ['MCX_INTERNAL_API_KEY'] /  / def fetch_quote(symbol='CRUDEOIL'): /     r = requests.get(f'{BASE_URL}/api/v1/market/quote/{symbol}', headers={'x-api-key': API_KEY}, timeout=10) /     r.raise_for_status() /     return r.json() /  / async def stream_crude(): /     ws_url = BASE_URL.replace('https://', 'wss://').replace('http://', 'ws://') + '/ws/v1/market' /     async with websockets.connect(ws_url, additional_headers={'x-api-key': API_KEY}) as ws: /         await ws.send(json.dumps({'action': 'subscribe', 'symbols': ['CRUDEOIL', 'CRUDEOILM']})) /         async for raw in ws: /             msg = json.loads(raw) /             if msg.get('type') in ('snapshot', 'quote'): /                 print(msg['instrument']['canonicalSymbol'], msg['data']['ltp'], msg['dataStatus']) |

Production Base URL: https://mcx.stillworks.in (proxied via Cloudflare Tunnel to https://mcx.stillworks.in)
Production WebSocket Base URL: wss://mcx.stillworks.in (wss://mcx.stillworks.in locally)
Exchange: Multi Commodity Exchange of India (MCX, segment MCX_COMM / MCX)
Instruments: CRUDEOIL (100 BBL/lot, ₹/barrel), CRUDEOILM (10 BBL/lot, ₹/barrel)
Upstream Providers:
Primary (Default, ₹0/month): Angel One SmartAPI (DATA_PROVIDER=angelone, https://smartapi.angelbroking.com/docs)
Secondary (₹499/month + GST): DhanHQ API v2 (DATA_PROVIDER=dhanhq, https://dhanhq.co/docs/v2/)
Timezone Standard: All timestamps include ISO-8601 UTC (timestamp) and Asia/Kolkata (timestampIst, UTC+05:30).
# Global HTTP Headers, Authentication & Rate Limits
Internal Authentication: All endpoints except GET /api/v1/health, POST /api/v1/auth/login, POST /api/v1/auth/logout, and GET /api/v1/auth/session require either INTERNAL_API_KEY (passed via x-api-key: <INTERNAL_API_KEY> or Authorization: Bearer <INTERNAL_API_KEY> for headless bots/services) or a signed HttpOnly mcx_session browser cookie obtained from POST /api/v1/auth/login. Missing/invalid credentials return 401 Unauthorized; unconfigured server secret fails closed with 503 Service Unavailable.
Internal Rate Limiting: MAX_RATE_LIMIT_PER_MIN (default 120 requests/minute per IP across /api/v1/*, returning 429 Too Many Requests with RateLimit-* headers).
CORS: Restricted to origins listed in ALLOWED_ORIGINS (non-browser server/cURL requests without an Origin header are permitted; disallowed browser origins receive 403 Forbidden).
Data Freshness Status (`dataStatus`):
LIVE: Upstream WebSocket connected and tick received within STALE_THRESHOLD_MS (default 15000 ms), or fresh REST snapshot during an open MCX session.
STALE: Feed disconnected, MCX session closed, or age exceeds STALE_THRESHOLD_MS. Never mislabeled as LIVE.
HISTORICAL: Historical OHLCV series or indicator computed from historical candles.
DELAYED: Reserved for delayed sources (not used by DhanHQ live feed).
UNAVAILABLE: No genuine upstream quote has been received (e.g., Dhan credentials not yet configured).
Licensing Restriction: Data returned by this API is licensed for personal quantitative research and personal algorithmic trading only. Redistribution or commercial publication is prohibited under DhanHQ Terms of Usage and MCX price dissemination rules.
# Part 1: System Endpoints
## 1.1 GET /api/v1/health
HTTP Method: GET
Full Internal URL Path: /api/v1/health
Purpose: Lightweight public liveness probe for load balancers, systemd, and process monitors.
Authentication: None (does not expose credentials or sensitive metadata).
Query Parameters: None.
Path Parameters: None.
Request Headers: Accept: application/json (optional).
Request Body: None.
Successful Response (`200 OK`):

| { /   "success": true, /   "status": "ok", /   "service": "mcx-crudeoil-market-data", /   "uptimeSeconds": 142, /   "timestamp": "2026-12-07T15:30:00.123Z", /   "timestampIst": "2026-12-07T21:00:00.123+05:30", /   "timezone": "Asia/Kolkata" / } |

Error Responses: 429 Too Many Requests if rate limit exceeded.
Example cURL:

| curl -s https://mcx.stillworks.in/api/v1/health |

Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/health'); / const health = await res.json(); |

Data Source: Local Node.js process state.
Data Timeliness: Real-time local server clock.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (default 120 req/min).
Restrictions: None.
## 1.2 GET /api/v1/status
HTTP Method: GET
Full Internal URL Path: /api/v1/status
Purpose: Detailed runtime health including MCX session window, TickWire registered providers, upstream WebSocket state, stale threshold, and tick validation counters.
Authentication: Required (x-api-key or Authorization: Bearer).
Query Parameters: None.
Path Parameters: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Request Body: None.
Successful Response (`200 OK`):

| { /   "success": true, /   "service": "mcx-crudeoil-market-data", /   "uptimeSeconds": 305, /   "timestamp": "2026-12-07T15:30:00.000Z", /   "timestampIst": "2026-12-07T21:00:00.000+05:30", /   "tickwireProviders": ["mcx-dhanhq"], /   "session": { /     "exchange": "MCX", /     "segment": "MCX_COMM", /     "timezone": "Asia/Kolkata", /     "istNow": "2026-12-07T21:00:00.000+05:30", /     "isOpen": true, /     "phase": "OPEN", /     "isWeekday": true, /     "usDstActive": false, /     "sessionWindowIst": "09:00-23:55" /   }, /   "providerConnected": true, /   "stats": { /     "staleThresholdMs": 15000, /     "websocket": { /       "state": "CONNECTED", /       "connected": true, /       "subscriptionCount": 2, /       "reconnectAttempts": 0, /       "reconnectCount": 0, /       "packetsReceived": 154, /       "lastTickAt": "2026-12-07T15:29:59.000Z" /     }, /     "validation": { /       "acceptedTicks": 150, /       "duplicateTicksDropped": 4, /       "invalidTicksRejected": 0 /     }, /     "trackedContracts": [ /       { /         "securityId": "576264", /         "symbol": "CRUDEOIL@2026-12-18", /         "dataStatus": "LIVE", /         "receivedAt": "2026-12-07T15:29:59.000Z" /       } /     ] /   } / } |

Error Responses: 401 Unauthorized, 429 Too Many Requests, 503 INTERNAL_AUTH_NOT_CONFIGURED.
Example cURL:

| curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/status |

Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/status', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); / const status = await res.json(); |

Data Source: Internal service telemetry + MCX session clock.
Data Timeliness: Real-time system telemetry.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min).
Restrictions: Internal monitoring only.
## 1.3 GET /api/v1/provider
HTTP Method: GET
Full Internal URL Path: /api/v1/provider
Purpose: Inspect active upstream provider capabilities and non-secret configuration flags.
Authentication: Required (x-api-key or Authorization: Bearer).
Query Parameters / Path Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "capabilities": { /     "provider": "dhanhq", /     "name": "DhanHQ API v2", /     "docsUrl": "https://dhanhq.co/docs/v2/", /     "exchange": "MCX", /     "segment": "MCX_COMM", /     "realtimeWebSocket": true, /     "restQuotes": true, /     "marketDepthLevels": 5, /     "historicalDaily": true, /     "historicalIntraday": true, /     "historicalIntradayIntervals": ["1m", "5m", "15m", "25m", "1h"], /     "historicalTradesArchive": false, /     "spotIndexAvailable": false /   }, /   "config": { /     "provider": "dhanhq", /     "exchange": "MCX", /     "authMode": "token", /     "hasClientId": false, /     "hasAccessToken": false, /     "hasTotpCredentials": false, /     "hasOauthAppCredentials": false, /     "internalAuthConfigured": true, /     "staleThresholdMs": 15000, /     "requestTimeoutMs": 15000, /     "defaultSubscriptionMode": "full" /   } / } |

Error Responses: 401, 429, 503.
Example cURL:

| curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/provider |

Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/provider', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: Local provider capability descriptor & sanitized env state.
Data Timeliness: Real-time static metadata.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min).
Restrictions: Never exposes upstream tokens, PINs, or secrets.
## 1.4 GET /api/v1/provider/connection
HTTP Method: GET
Full Internal URL Path: /api/v1/provider/connection
Purpose: Report upstream DhanHQ authentication status, token expiry, WebSocket connection state, and optionally verify live /v2/profile against DhanHQ.
Authentication: Required (x-api-key or Authorization: Bearer).
Query Parameters: verify (true | false, optional; when true, invokes GET https://api.dhan.co/v2/profile).
Path Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "connection": { /     "provider": "dhanhq", /     "auth": { /       "authMode": "token", /       "hasClientId": true, /       "hasAccessToken": true, /       "tokenExpiresAt": "2026-12-08T10:00:00.000Z", /       "tokenExpired": false, /       "canAutoGenerateTotp": false, /       "autoRenewEnabled": true, /       "profile": null /     }, /     "websocket": { /       "state": "CONNECTED", /       "connected": true, /       "subscriptionCount": 2, /       "reconnectAttempts": 0, /       "reconnectCount": 0, /       "packetsReceived": 48, /       "lastConnectedAt": "2026-12-07T15:00:00.000Z", /       "lastMessageAt": "2026-12-07T15:30:00.000Z", /       "lastTickAt": "2026-12-07T15:30:00.000Z", /       "lastDisconnectReason": null, /       "lastError": null /     } /   } / } |

Error Responses: 401, 429, 503. If verify=true and DhanHQ credentials are invalid/missing, profileError describes the auth failure without leaking secrets.
Example cURL:

| curl -s -H "x-api-key: $INTERNAL_API_KEY" "https://mcx.stillworks.in/api/v1/provider/connection?verify=true" |

Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/provider/connection?verify=true', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: Local auth/WS manager + optional DhanHQ /v2/profile.
Data Timeliness: Real-time connection state.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min); upstream /profile capped at 20 req/s.
Restrictions: No upstream token values are returned.
# Part 2: Instruments and Contracts
## 2.1 GET /api/v1/instruments
HTTP Method: GET
Full Internal URL Path: /api/v1/instruments
Purpose: List supported MCX Crude Oil instrument roots (CRUDEOIL and CRUDEOILM) with official MCX contract multipliers and tick specifications.
Authentication: Required.
Query Parameters / Path Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "exchange": "MCX", /   "segment": "MCX_COMM", /   "currency": "INR", /   "instruments": [ /     { /       "symbol": "CRUDEOIL", /       "name": "MCX Crude Oil Futures", /       "exchange": "MCX", /       "segment": "MCX_COMM", /       "instrumentType": "FUTCOM", /       "currency": "INR", /       "priceUnit": "INR / barrel", /       "contractSizeBarrels": 100, /       "tickSizeInr": 1, /       "tickValueInr": 100, /       "assetClass": "future" /     }, /     { /       "symbol": "CRUDEOILM", /       "name": "MCX Crude Oil Mini Futures", /       "exchange": "MCX", /       "segment": "MCX_COMM", /       "instrumentType": "FUTCOM", /       "currency": "INR", /       "priceUnit": "INR / barrel", /       "contractSizeBarrels": 10, /       "tickSizeInr": 1, /       "tickValueInr": 10, /       "assetClass": "future" /     } /   ] / } |

Error Responses: 401, 429, 503.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/instruments
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/instruments', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: MCX official Crude Oil contract specifications.
Data Timeliness: Reference metadata.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min).
Restrictions: Covers MCX CRUDEOIL and CRUDEOILM futures only.
## 2.2 GET /api/v1/instruments/:symbol
HTTP Method: GET
Full Internal URL Path: /api/v1/instruments/:symbol
Purpose: Resolve a symbol (CRUDEOIL, CRUDEOILM, CRUDEOIL@2026-12, CRUDEOIL-18Dec2026-FUT, or numeric securityId) into its active DhanHQ contract and TickWire 0.8.0 Instrument.
Authentication: Required.
Path Parameters: symbol (string, required).
Query Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "exchange": "MCX", /   "instrument": { /     "exchange": "MCX", /     "exchangeSegment": "MCX_COMM", /     "securityId": "576264", /     "underlyingSymbol": "CRUDEOIL", /     "tradingSymbol": "CRUDEOIL-18Dec2026-FUT", /     "displayName": "CRUDEOIL DEC FUT", /     "canonicalSymbol": "CRUDEOIL@2026-12-18", /     "instrumentType": "FUTCOM", /     "currency": "INR", /     "expiryDate": "2026-12-18", /     "expiryMonth": "2026-12", /     "lotUnits": 1, /     "contractSizeBarrels": 100, /     "tickSizePaise": 100, /     "tickSizeInr": 1, /     "upperCircuitLimit": 8026, /     "lowerCircuitLimit": 7410, /     "freezeQty": 100, /     "tickwireInstrument": { /       "symbol": "CRUDEOIL@2026-12-18", /       "base": "CRUDEOIL", /       "quote": "INR", /       "assetClass": "future", /       "expiry": "2026-12-18", /       "native": "576264" /     } /   } / } |

Error Responses: 400 INVALID_ARGUMENT (unknown symbol), 401, 429, 502 UPSTREAM_PROVIDER_ERROR.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/instruments/CRUDEOIL
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/instruments/CRUDEOIL@2027-01', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: DhanHQ Public Scrip Master CSV (api-scrip-master-detailed.csv).
Data Timeliness: Reference master (cached up to SCRIP_CACHE_TTL_MS, default 6h).
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min).
Restrictions: Only active MCX CRUDEOIL and CRUDEOILM futures resolve.
## 2.3 GET /api/v1/contracts
HTTP Method: GET
Full Internal URL Path: /api/v1/contracts
Purpose: List all active (non-expired) CRUDEOIL and CRUDEOILM futures contracts discovered from DhanHQ Scrip Master.
Authentication: Required.
Query Parameters: root (CRUDEOIL | CRUDEOILM, optional), refresh (true | false, optional, forces live CSV reload).
Path Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "exchange": "MCX", /   "source": "dhan-scrip-master-live", /   "lastLoadedAt": "2026-12-07T15:00:00.000Z", /   "count": 12, /   "contracts": [] / } |

Error Responses: 401, 429, 502, 503.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" "https://mcx.stillworks.in/api/v1/contracts?root=CRUDEOIL"
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/contracts?refresh=true', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: DhanHQ Public Scrip Master CSV (no broker credentials required).
Data Timeliness: Daily exchange reference master.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min).
Restrictions: Automatically filters out expired contracts relative to IST date.
## 2.4 GET /api/v1/contracts/active
HTTP Method: GET
Full Internal URL Path: /api/v1/contracts/active
Purpose: Return the current front-month (nearest expiry) active contracts for CRUDEOIL and CRUDEOILM.
Authentication: Required.
Query Parameters / Path Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "exchange": "MCX", /   "activeContracts": { /     "CRUDEOIL": { "securityId": "576264", "tradingSymbol": "CRUDEOIL-18Dec2026-FUT", "expiryDate": "2026-12-18" }, /     "CRUDEOILM": { "securityId": "576265", "tradingSymbol": "CRUDEOILM-18Dec2026-FUT", "expiryDate": "2026-12-18" } /   } / } |

Error Responses: 401, 429, 502, 503.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/contracts/active
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/contracts/active', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: DhanHQ Public Scrip Master CSV.
Data Timeliness: Daily reference master.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min).
Restrictions: None beyond internal auth.
## 2.5 GET /api/v1/contracts/expiries
HTTP Method: GET
Full Internal URL Path: /api/v1/contracts/expiries
Purpose: Return sorted upcoming MCX expiry dates (YYYY-MM-DD) for CRUDEOIL and CRUDEOILM.
Authentication: Required.
Query Parameters / Path Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "exchange": "MCX", /   "expiries": { /     "CRUDEOIL": ["2026-12-18", "2027-01-19", "2027-02-19", "2027-03-19"], /     "CRUDEOILM": ["2026-12-18", "2027-01-19", "2027-02-19", "2027-03-19"] /   } / } |

Error Responses: 401, 429, 502, 503.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/contracts/expiries
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/contracts/expiries', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: DhanHQ Public Scrip Master CSV.
Data Timeliness: Daily reference master.
Rate Limits: MAX_RATE_LIMIT_PER_MIN.
Restrictions: None beyond internal auth.
# Part 3: Live Market Data Endpoints
## 3.1 GET /api/v1/market/quote/:symbol
HTTP Method: GET
Full Internal URL Path: /api/v1/market/quote/:symbol
Purpose: Retrieve full normalized market quote including LTP, best bid/ask, OHLC, volume, OI, circuit limits, 5-level depth, exchange/IST timestamps, and strict dataStatus.
Authentication: Required.
Path Parameters: symbol (CRUDEOIL, CRUDEOILM, CRUDEOIL@YYYY-MM, etc.).
Query Parameters: rest (true | false, default true; when false, reads cached WebSocket snapshot only without REST fallback).
Request Headers: x-api-key: <INTERNAL_API_KEY>
Request Body: None.
Successful Response (`200 OK`):

| { /   "success": true, /   "provider": "dhanhq", /   "exchange": "MCX", /   "instrument": { /     "symbol": "CRUDEOIL", /     "tradingSymbol": "CRUDEOIL-18Dec2026-FUT", /     "canonicalSymbol": "CRUDEOIL@2026-12-18", /     "securityId": "576264", /     "name": "CRUDEOIL DEC FUT", /     "currency": "INR", /     "expiry": "2026-12-18", /     "tickSize": 1, /     "lotSize": 1, /     "contractSizeBarrels": 100 /   }, /   "data": { /     "ltp": 6160, /     "ltq": 5, /     "bid": 6159, /     "ask": 6161, /     "bidSize": 10, /     "askSize": 15, /     "open": 6100, /     "high": 6150, /     "low": 6090, /     "close": 6080, /     "previousClose": 6080, /     "averagePrice": 6155, /     "volume": 42000, /     "totalBuyQuantity": 700, /     "totalSellQuantity": 500, /     "openInterest": 15000, /     "previousOpenInterest": null, /     "oiDayHigh": 15200, /     "oiDayLow": 14800, /     "change": 80, /     "percentChange": 1.32, /     "upperCircuitLimit": 8026, /     "lowerCircuitLimit": 7410 /   }, /   "depth": { /     "levels": 5, /     "buy": [{ "price": 6159, "quantity": 10, "orders": 1 }], /     "sell": [{ "price": 6161, "quantity": 15, "orders": 2 }] /   }, /   "timestamp": "2026-12-07T15:30:00.000Z", /   "timestampIst": "2026-12-07T21:00:00.000+05:30", /   "lastTradeTimestamp": "2026-12-07T15:30:00.000Z", /   "lastTradeTimestampIst": "2026-12-07T21:00:00.000+05:30", /   "receivedAt": "2026-12-07T15:30:00.050Z", /   "receivedAtIst": "2026-12-07T21:00:00.050+05:30", /   "timezone": "Asia/Kolkata", /   "source": "ws:full", /   "dataStatus": "LIVE" / } |

Error Responses: 400 INVALID_ARGUMENT, 401 UNAUTHORIZED, 429, 503 MARKET_DATA_UNAVAILABLE (or UPSTREAM_AUTH_REQUIRED).
Example cURL:

| curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/market/quote/CRUDEOIL |

Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/market/quote/CRUDEOIL', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); / const quote = await res.json(); |

Data Source: DhanHQ WebSocket v2 (wss://api-feed.dhan.co) primary, REST POST /v2/marketfeed/quote fallback.
Data Timeliness: Real-time (LIVE) when connected and fresh within STALE_THRESHOLD_MS; STALE otherwise.
Rate Limits: Internal MAX_RATE_LIMIT_PER_MIN; upstream REST fallback throttled to 1 req/s.
Restrictions: Non-redistributable personal quantitative/trading use only.
## 3.2 GET /api/v1/market/ticker/:symbol
HTTP Method: GET
Full Internal URL Path: /api/v1/market/ticker/:symbol
Purpose: Compact snapshot returning LTP, LTQ, previous close, net/percent change, volume, and OI.
Authentication: Required.
Path Parameters: symbol.
Query Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "provider": "dhanhq", /   "exchange": "MCX", /   "instrument": { "symbol": "CRUDEOIL", "canonicalSymbol": "CRUDEOIL@2026-12-18", "securityId": "576264", "currency": "INR", "expiry": "2026-12-18" }, /   "data": { "ltp": 6160, "ltq": 5, "previousClose": 6080, "change": 80, "percentChange": 1.32, "volume": 42000, "openInterest": 15000 }, /   "timestamp": "2026-12-07T15:30:00.000Z", /   "timestampIst": "2026-12-07T21:00:00.000+05:30", /   "receivedAt": "2026-12-07T15:30:00.050Z", /   "timezone": "Asia/Kolkata", /   "dataStatus": "LIVE" / } |

Error Responses: 400, 401, 429, 503.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/market/ticker/CRUDEOIL
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/market/ticker/CRUDEOIL', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: DhanHQ WebSocket / REST quote snapshot.
Data Timeliness: Real-time (LIVE) or STALE.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min); upstream REST fallback 1 req/s.
Restrictions: Non-redistributable.
## 3.3 GET /api/v1/market/depth/:symbol
HTTP Method: GET
Full Internal URL Path: /api/v1/market/depth/:symbol
Purpose: Return Level 2 order book depth (best 5 bid & ask levels with price, quantity, order count, plus aggregate buy/sell quantities).
Authentication: Required.
Path Parameters: symbol.
Query Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "provider": "dhanhq", /   "exchange": "MCX", /   "instrument": { "symbol": "CRUDEOIL", "canonicalSymbol": "CRUDEOIL@2026-12-18", "securityId": "576264", "currency": "INR", "expiry": "2026-12-18" }, /   "maxSupportedDepthLevels": 5, /   "depth": { /     "levels": 5, /     "buy": [{ "price": 6159, "quantity": 10, "orders": 1 }], /     "sell": [{ "price": 6161, "quantity": 15, "orders": 2 }] /   }, /   "totalBuyQuantity": 700, /   "totalSellQuantity": 500, /   "timestamp": "2026-12-07T15:30:00.000Z", /   "timestampIst": "2026-12-07T21:00:00.000+05:30", /   "receivedAt": "2026-12-07T15:30:00.050Z", /   "timezone": "Asia/Kolkata", /   "dataStatus": "LIVE" / } |

Error Responses: 400, 401, 429, 503 DEPTH_UNAVAILABLE.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/market/depth/CRUDEOIL
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/market/depth/CRUDEOIL', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: DhanHQ WebSocket Full (8) or REST POST /v2/marketfeed/quote.
Data Timeliness: Real-time (LIVE) or STALE.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min).
Restrictions: Capped at 5 levels for MCX_COMM (20/200-level depth on DhanHQ is NSE-only).
## 3.4 GET /api/v1/market/ohlc/:symbol
HTTP Method: GET
Full Internal URL Path: /api/v1/market/ohlc/:symbol
Purpose: Retrieve current session Open, High, Low, Close, Previous Close, ATP, and Volume.
Authentication: Required.
Path Parameters: symbol.
Query Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "provider": "dhanhq", /   "exchange": "MCX", /   "instrument": { "symbol": "CRUDEOIL", "canonicalSymbol": "CRUDEOIL@2026-12-18", "securityId": "576264", "currency": "INR", "expiry": "2026-12-18" }, /   "data": { "open": 6100, "high": 6150, "low": 6090, "close": 6080, "previousClose": 6080, "ltp": 6160, "averagePrice": 6155, "volume": 42000 }, /   "timestamp": "2026-12-07T15:30:00.000Z", /   "timestampIst": "2026-12-07T21:00:00.000+05:30", /   "receivedAt": "2026-12-07T15:30:00.050Z", /   "timezone": "Asia/Kolkata", /   "dataStatus": "LIVE" / } |

Error Responses: 400, 401, 429, 503 OHLC_UNAVAILABLE.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/market/ohlc/CRUDEOIL
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/market/ohlc/CRUDEOIL', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: DhanHQ WebSocket / REST quote snapshot.
Data Timeliness: Real-time (LIVE) or STALE.
Rate Limits: MAX_RATE_LIMIT_PER_MIN (120 req/min).
Restrictions: Non-redistributable.
# Part 4: Historical Data Endpoints
## 4.1 GET /api/v1/history/candles/:symbol
HTTP Method: GET
Full Internal URL Path: /api/v1/history/candles/:symbol
Purpose: Fetch historical OHLCV candles via the TickWire mcx-dhanhq adapter, cached in FileStore with gap/duplicate/alignment quality diagnostics.
Authentication: Required.
Path Parameters: symbol.
Query Parameters:
timeframe: 1m | 5m | 15m | 25m | 1h | 1d (default 15m). Unsupported timeframes return 501.
from: ISO-8601 timestamp or TickWire duration (7d, 2w, 1mo), optional.
to: ISO-8601 timestamp or epoch ms, optional (default: now).
limit: integer 1..5000 (default 200).
useCache: true | false (default true).
Request Headers: x-api-key: <INTERNAL_API_KEY>
Request Body: None.
Successful Response (`200 OK`):

| { /   "success": true, /   "provider": "dhanhq", /   "exchange": "MCX", /   "instrument": { /     "symbol": "CRUDEOIL", /     "tradingSymbol": "CRUDEOIL-18Dec2026-FUT", /     "canonicalSymbol": "CRUDEOIL@2026-12-18", /     "securityId": "576264", /     "currency": "INR", /     "expiry": "2026-12-18" /   }, /   "timeframe": "15m", /   "timezone": "Asia/Kolkata", /   "dataStatus": "HISTORICAL", /   "count": 30, /   "quality": { /     "gapsCount": 0, /     "gaps": [], /     "duplicatesCount": 0, /     "unordered": false, /     "misalignedCount": 0 /   }, /   "candles": [ /     { /       "time": 1796626800000, /       "timestamp": "2026-12-07T07:00:00.000Z", /       "timestampIst": "2026-12-07T12:30:00.000+05:30", /       "open": 6100, /       "high": 6106, /       "low": 6096, /       "close": 6103, /       "volume": 2000, /       "closed": true /     } /   ] / } |

Error Responses: 400 INVALID_ARGUMENT, 401, 429, 501 NOT_SUPPORTED (unsupported timeframe), 502 UPSTREAM_PROVIDER_ERROR, 503 UPSTREAM_AUTH_REQUIRED.
Example cURL:

| curl -s -H "x-api-key: $INTERNAL_API_KEY" "https://mcx.stillworks.in/api/v1/history/candles/CRUDEOIL?timeframe=15m&limit=50" |

Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/history/candles/CRUDEOIL?timeframe=15m&limit=50', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); / const history = await res.json(); |

Data Source: DhanHQ POST /v2/charts/intraday or POST /v2/charts/historical + local TickWire FileStore.
Data Timeliness: Historical (HISTORICAL; latest bar may have closed: false if currently forming).
Rate Limits: Upstream Data API limit 5 req/s, 100,000 req/day.
Restrictions: Intraday history up to 5 years (chunked automatically in <=90-day upstream windows).
## 4.2 GET /api/v1/history/trades/:symbol
HTTP Method: GET
Full Internal URL Path: /api/v1/history/trades/:symbol
Purpose: Explicitly report unavailability of historical tick-by-tick trade archives from DhanHQ (never fabricates historical trades).
Authentication: Required.
Path Parameters: symbol.
Query Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response: None (not supported upstream).
Error Response (`501 Not Implemented`):

| { /   "success": false, /   "provider": "dhanhq", /   "exchange": "MCX", /   "error": { /     "code": "HISTORICAL_TRADES_NOT_SUPPORTED", /     "message": "DhanHQ API v2 does not provide a historical tick-by-tick trade archive endpoint. Use /ws/v1/market for real-time trade updates or /api/v1/history/candles/:symbol for OHLCV bars." /   } / } |

Example cURL: curl -i -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/history/trades/CRUDEOIL
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/history/trades/CRUDEOIL', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); // res.status === 501 |

Data Source: Provider capability boundary.
Data Timeliness: Unavailable (501).
Rate Limits: MAX_RATE_LIMIT_PER_MIN.
Restrictions: Use /ws/v1/market for real-time trade updates.
## 4.3 GET /api/v1/history/available/:symbol
HTTP Method: GET
Full Internal URL Path: /api/v1/history/available/:symbol
Purpose: Inspect supported historical candle timeframes, upstream retention limits, and local FileStore cached date ranges.
Authentication: Required.
Path Parameters: symbol.
Query Parameters / Body: None.
Request Headers: x-api-key: <INTERNAL_API_KEY>
Successful Response (`200 OK`):

| { /   "success": true, /   "provider": "dhanhq", /   "exchange": "MCX", /   "instrument": { "symbol": "CRUDEOIL", "canonicalSymbol": "CRUDEOIL@2026-12-18", "securityId": "576264", "expiry": "2026-12-18" }, /   "supportedCandleTimeframes": ["1m", "5m", "15m", "25m", "1h", "1d"], /   "intradayMaxLookbackYears": 5, /   "intradayMaxWindowDaysPerRequest": 90, /   "dailyLookback": "since contract inception", /   "historicalTradesSupported": false, /   "cached": { /     "15m": { "cachedCandles": 30, "firstTimestamp": "...", "lastTimestamp": "..." } /   } / } |

Error Responses: 400, 401, 429, 503.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" https://mcx.stillworks.in/api/v1/history/available/CRUDEOIL
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/history/available/CRUDEOIL', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: Local TickWire FileStore + DhanHQ capability metadata.
Data Timeliness: Local cache metadata.
Rate Limits: MAX_RATE_LIMIT_PER_MIN.
Restrictions: None beyond internal auth.
# Part 5: Technical Indicator Endpoints (TickWire 0.8.0)
All four indicator endpoints compute indicators strictly from genuine historical candles via TickWire's built-in rsi(), ema(), macd(), and atr() functions. Never computed on stale or fabricated prices.
## 5.1 GET /api/v1/indicators/rsi/:symbol
HTTP Method: GET | Path: /api/v1/indicators/rsi/:symbol
Purpose: Compute Wilder's Relative Strength Index (rsi).
Authentication: Required.
Path Parameters: symbol.
Query Parameters: timeframe (default 15m), period (2..200, default 14), limit (1..5000, default 200).
Request Headers: x-api-key: <INTERNAL_API_KEY> | Body: None.
Successful Response (`200 OK`):

| { /   "success": true, /   "provider": "dhanhq", /   "exchange": "MCX", /   "instrument": { "symbol": "CRUDEOIL", "canonicalSymbol": "CRUDEOIL@2026-12-18", "securityId": "576264", "currency": "INR", "expiry": "2026-12-18" }, /   "indicator": "rsi", /   "params": { "period": 14 }, /   "timeframe": "15m", /   "timezone": "Asia/Kolkata", /   "dataStatus": "HISTORICAL", /   "latest": { "time": 1796653500000, "timestamp": "2026-12-07T15:45:00.000Z", "timestampIst": "2026-12-07T21:15:00.000+05:30", "close": 6142, "value": 68.42 }, /   "count": 26, /   "series": [] / } |

Error Responses: 400, 401, 429, 501 (unsupported timeframe), 503 UPSTREAM_AUTH_REQUIRED.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" "https://mcx.stillworks.in/api/v1/indicators/rsi/CRUDEOIL?timeframe=15m&period=14"
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/indicators/rsi/CRUDEOIL?timeframe=15m&period=14', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: TickWire rsi() over DhanHQ historical candles.
Data Timeliness: Historical (HISTORICAL).
Rate Limits: MAX_RATE_LIMIT_PER_MIN (upstream history 5 req/s).
Restrictions: Requires sufficient historical candles (>= period + 1).
## 5.2 GET /api/v1/indicators/ema/:symbol
HTTP Method: GET | Path: /api/v1/indicators/ema/:symbol
Purpose: Compute Exponential Moving Average (ema).
Authentication: Required.
Path Parameters: symbol.
Query Parameters: timeframe (default 15m), period (1..500, default 20), limit (default 200).
Request Headers: x-api-key: <INTERNAL_API_KEY> | Body: None.
Successful Response (`200 OK`): Same envelope with "indicator": "ema", "params": { "period": 20 }, numeric value.
Error Responses: 400, 401, 429, 501, 503.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" "https://mcx.stillworks.in/api/v1/indicators/ema/CRUDEOIL?timeframe=15m&period=20"
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/indicators/ema/CRUDEOIL?timeframe=15m&period=20', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: TickWire ema() over DhanHQ historical candles.
Data Timeliness: Historical (HISTORICAL).
Rate Limits & Restrictions: Same as RSI.
## 5.3 GET /api/v1/indicators/macd/:symbol
HTTP Method: GET | Path: /api/v1/indicators/macd/:symbol
Purpose: Compute Moving Average Convergence Divergence (macd).
Authentication: Required.
Path Parameters: symbol.
Query Parameters: timeframe (default 15m), fast (1..200, default 12), slow (2..300, default 26, must exceed fast), signalPeriod (1..100, default 9), limit (default 200).
Request Headers: x-api-key: <INTERNAL_API_KEY> | Body: None.
Successful Response (`200 OK`): Same envelope with "indicator": "macd", "value": { "macd": number, "signal": number, "histogram": number }.
Error Responses: 400 (e.g. fast >= slow), 401, 429, 501, 503.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" "https://mcx.stillworks.in/api/v1/indicators/macd/CRUDEOIL?timeframe=15m"
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/indicators/macd/CRUDEOIL?timeframe=15m', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: TickWire macd() over DhanHQ historical candles.
Data Timeliness: Historical (HISTORICAL).
Rate Limits & Restrictions: Same as RSI.
## 5.4 GET /api/v1/indicators/atr/:symbol
HTTP Method: GET | Path: /api/v1/indicators/atr/:symbol
Purpose: Compute Average True Range (atr) using high/low/close bars.
Authentication: Required.
Path Parameters: symbol.
Query Parameters: timeframe (default 15m), period (1..200, default 14), limit (default 200).
Request Headers: x-api-key: <INTERNAL_API_KEY> | Body: None.
Successful Response (`200 OK`): Same envelope with "indicator": "atr", "params": { "period": 14 }, numeric value.
Error Responses: 400, 401, 429, 501, 503.
Example cURL: curl -s -H "x-api-key: $INTERNAL_API_KEY" "https://mcx.stillworks.in/api/v1/indicators/atr/CRUDEOIL?timeframe=15m&period=14"
Example JavaScript:

| const res = await fetch('https://mcx.stillworks.in/api/v1/indicators/atr/CRUDEOIL?timeframe=15m&period=14', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); |

Data Source: TickWire atr() over DhanHQ historical candles.
Data Timeliness: Historical (HISTORICAL).
Rate Limits & Restrictions: Same as RSI.
# Part 6: Internal WebSocket Streaming API
## Endpoints
Market Stream: wss://mcx.stillworks.in/ws/v1/market
Status Stream: wss://mcx.stillworks.in/ws/v1/status
## Authentication Procedure
Pass INTERNAL_API_KEY during the HTTP upgrade handshake using one of:
Header x-api-key: <INTERNAL_API_KEY> (recommended for server/Node.js clients)
Header Authorization: Bearer <INTERNAL_API_KEY>
Query parameter ?apiKey=<INTERNAL_API_KEY> (for clients unable to set upgrade headers)
Unauthenticated upgrades are rejected immediately with HTTP/1.1 401 Unauthorized.
## Subscription & Unsubscription Messages (/ws/v1/market)

| { "action": "subscribe", "symbols": ["CRUDEOIL", "CRUDEOILM"] } |


| { "action": "unsubscribe", "symbols": ["CRUDEOILM"] } |


| { "action": "ping" } |

## Incoming Server Messages
Welcome: { "type": "welcome", "endpoint": "/ws/v1/market", "provider": "dhanhq", "exchange": "MCX", "timestamp": "..." }
Initial Snapshot / Live Quote Update: { "type": "snapshot" | "quote", "success": true, "provider": "dhanhq", "exchange": "MCX", "instrument": {...}, "data": {...}, "depth": {...}, "timestamp": "...", "timestampIst": "...", "dataStatus": "LIVE" | "STALE" | "UNAVAILABLE" }
Heartbeat (every 15s): { "type": "heartbeat", "timestamp": "...", "timestampIst": "...+05:30" }
Upstream Connection Change: { "type": "provider_status", "connected": true|false, "state": "CONNECTED"|"RECONNECTING"|..., "session": {...} }
Error: { "type": "error", "code": "INVALID_JSON" | "INVALID_REQUEST" | "SUBSCRIBE_FAILED" | "UNKNOWN_ACTION", "message": "..." }
## Reconnection Behaviour
Upstream DhanHQ WebSocket reconnects automatically with exponential backoff (1s -> 30s, factor=2, jitter=0.2) and restores all subscribed MCX instruments automatically upon reconnect.
When upstream disconnects, downstream /ws/v1/market and /ws/v1/status clients receive a provider_status event immediately and any cached quotes report dataStatus: "STALE".
## Example JavaScript WebSocket Client

| import WebSocket from 'ws'; /  / const ws = new WebSocket('wss://mcx.stillworks.in/ws/v1/market', { /   headers: { 'x-api-key': process.env.INTERNAL_API_KEY }, / }); /  / ws.on('open', () => { /   ws.send(JSON.stringify({ action: 'subscribe', symbols: ['CRUDEOIL', 'CRUDEOILM'] })); / }); /  / ws.on('message', (raw) => { /   const msg = JSON.parse(raw.toString()); /   if (msg.type === 'quote') { /     console.log(msg.instrument.canonicalSymbol, 'LTP:', msg.data.ltp, 'Status:', msg.dataStatus); /   } / }); |

# Part 7: Upstream Provider References (Verified Official APIs)
## 7.1 Primary Provider (Default, ₹0/month): Angel One SmartAPI
Verified directly against official SmartAPI docs (https://smartapi.angelbroking.com/docs) and angel-one/smartapi-javascript:

| Purpose | Method & Verified Official URL | Required Headers / Auth | Rate Limit |
| Scrip Master JSON | GET https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json | Public (no auth) | Daily BOD file; cached locally |
| Login (Client + MPIN + TOTP) | POST https://apiconnect.angelone.in/rest/auth/angelbroking/user/v1/loginByPassword | X-PrivateKey, X-UserType: USER, X-SourceID: WEB, IP/MAC headers | Auth rate limit |
| Refresh JWT | POST https://apiconnect.angelone.in/rest/auth/angelbroking/jwt/v1/generateTokens | Authorization: Bearer <jwt>, X-PrivateKey, { refreshToken } | Auth rate limit |
| User Profile | GET https://apiconnect.angelone.in/rest/secure/angelbroking/user/v1/getProfile | Authorization: Bearer <jwt>, X-PrivateKey, IP/MAC headers | Profile rate limit |
| Market Quote Snapshot | POST https://apiconnect.angelone.in/rest/secure/angelbroking/market/v1/quote | Authorization: Bearer <jwt>, X-PrivateKey; body { mode: "FULL", exchangeTokens: { MCX: ["576264"] } } | 1 req/s, max 50 tokens/req |
| Historical Candles | POST https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData | Authorization: Bearer <jwt>, X-PrivateKey; intervals ONE_MINUTE (30d), THREE_MINUTE (60d), FIVE_MINUTE (100d), TEN_MINUTE (100d), FIFTEEN_MINUTE (200d), THIRTY_MINUTE (200d), ONE_HOUR (400d), ONE_DAY (2000d) | 3 req/s, 180/min, 5,000/hr |
| Live WebSocket 2.0 | WSS wss://smartapisocket.angelone.in/smart-stream | Headers: x-client-code, Authorization, x-api-key, x-feed-token | Heartbeat text 'ping' every 10s |

WebSocket 2.0 Subscribe JSON: {"action": 1, "params": {"mode": 3, "tokenList": [{"exchangeType": 5, "tokens": ["576264"]}]}} (exchangeType: 5 = mcx_fo; mode: 1 LTP, 2 Quote, 3 SnapQuote).
WebSocket 2.0 Binary Responses (Little-Endian, prices in paise / 100): Mode 1 LTP (51B), Mode 2 Quote (123B), Mode 3 SnapQuote (379B incl. 5-level buy/sell depth, OI, exchange & trade timestamps, circuit limits).
Limitations: 20-level Mode 4 depth is nse_cm only (MCX supports 5-level depth via SnapQuote). No historical tick-by-tick trade archive REST endpoint.
## 7.2 Secondary Provider (₹499/mo + GST): DhanHQ API v2
All upstream endpoints, headers, and binary specifications below are verified directly against official DhanHQ documentation (https://dhanhq.co/docs/v2/) and official dhan-oss/DhanHQ-py:

| Purpose | Method & Verified Official URL | Required Auth / Headers | Rate Limit |
| Scrip Master (Detailed CSV) | GET https://images.dhan.co/api-data/api-scrip-master-detailed.csv | Public (no auth) | Reasonable caching (daily BOD file) |
| Scrip Master (Compact CSV) | GET https://images.dhan.co/api-data/api-scrip-master.csv | Public (no auth) | Reasonable caching |
| Generate Token (PIN + TOTP) | POST https://auth.dhan.co/app/generateAccessToken?dhanClientId=...&pin=...&totp=... | Query params dhanClientId, pin, totp | Auth rate limit |
| OAuth Generate Consent | POST https://auth.dhan.co/app/generate-consent?client_id=... | Headers: app_id, app_secret | Auth rate limit |
| OAuth Consume Consent | GET https://auth.dhan.co/app/consumeApp-consent?tokenId=... | Headers: app_id, app_secret | Auth rate limit |
| Renew Token | GET https://api.dhan.co/v2/RenewToken | Headers: access-token, dhanClientId | 20 req/s (Non-Trading) |
| User Profile / Plan Check | GET https://api.dhan.co/v2/profile | Headers: access-token, dhanClientId | 20 req/s (Non-Trading) |
| Market Quote Snapshot | POST https://api.dhan.co/v2/marketfeed/quote (also /ltp, /ohlc) | Headers: access-token, client-id, Content-Type: application/json | 1 req/s, max 1,000 instruments/req |
| Daily Historical Candles | POST https://api.dhan.co/v2/charts/historical | Headers: access-token, client-id, Content-Type: application/json | 5 req/s, 100,000/day |
| Intraday Historical Candles | POST https://api.dhan.co/v2/charts/intraday | Headers: access-token, client-id, Content-Type: application/json | 5 req/s, 100,000/day (intervals 1,5,15,25,60; max 90 days/call, 5 yrs history) |
| Live Market Feed WebSocket | WSS wss://api-feed.dhan.co?version=2&token=<JWT>&clientId=<ID>&authType=2 | Query params version=2, token, clientId, authType=2 | Max 5 concurrent sockets, 5,000 instruments/socket, 100/msg |

WebSocket Subscription JSON: {"RequestCode": 21, "InstrumentCount": 1, "InstrumentList": [{"ExchangeSegment": "MCX_COMM", "SecurityId": "576264"}]} (15 Ticker, 17 Quote, 19 Depth, 21 Full; +1 to unsubscribe; 12 disconnect).
WebSocket Binary Responses (Little-Endian): Code 2 Ticker (16B), Code 3 Depth (112B), Code 4 Quote (50B), Code 5 OI (12B), Code 6 Prev Close (16B), Code 7 Status (8B), Code 8 Full (162B incl. 5-level depth), Code 50 Server Disconnect (805–809).
Token Expiration: DhanHQ JWT access tokens expire 24 hours after issuance (RenewToken extends an active non-expired token by another 24 hours).
Provider Limitations:
MCX_COMM provides 5-level depth (20-level and 200-level endpoints are NSE_EQ/NSE_FNO only).
No historical raw tick-by-tick trade REST endpoint.
Requires an active Dhan account + MCX segment + ₹499/month + GST Data API subscription.
# Part 8: Dashboard PIN Session Auth & MCX Crude Oil Options / Greeks
## 8.1 PIN Session Authentication (/api/v1/auth/*)
Browser clients (the TradingView-style dashboard / and developer portal /api-docs.html) authenticate via PIN without embedding INTERNAL_API_KEY in frontend code:
GET /api/v1/auth/session (public): Returns { success: true, authenticated: boolean, method: "pin-session" | "api-key" | null, pinLoginEnabled: boolean }.
POST /api/v1/auth/login (public, rate-limited): Accepts JSON {"pin":"<DASHBOARD_PIN>"} and sets an HMAC-SHA256 signed HttpOnly; SameSite=Lax cookie (mcx_session) recognized by both REST endpoints and /ws/v1/market.
POST /api/v1/auth/logout (public): Clears the mcx_session cookie.
## 8.2 GET /api/v1/options/expiries
HTTP Method: GET
Auth: Required (x-api-key, Authorization: Bearer, or mcx_session cookie)
Query Parameters: root (optional: CRUDEOIL or CRUDEOILM)
Purpose: Lists active MCX Crude Oil (OPTFUT) option expiry dates in ascending ISO YYYY-MM-DD order.
## 8.3 GET /api/v1/options/contracts
HTTP Method: GET
Auth: Required
Query Parameters: root (CRUDEOIL | CRUDEOILM), expiry (YYYY-MM-DD), optionType (CE | PE)
Purpose: Lists active MCX Crude Oil option contracts with exact INR strikes, 0.10 tick size, barrel lot size (100 / 10), and Angel One / canonical identifiers (CRUDEOIL16DEC267650CE or CRUDEOIL@2026-12-16:7650CE). Note: Historical candles (/api/v1/history/candles/:symbol), live quotes (/api/v1/market/quote/:symbol), and WebSocket /ws/v1/market subscriptions accept both futures and option symbols directly.
## 8.4 GET /api/v1/options/chain/:root (with Black-76 Derived Greeks)
HTTP Method: GET
Path / Query Parameters: :root (CRUDEOIL | CRUDEOILM), expiry (YYYY-MM-DD, defaults to nearest option expiry), strikes (1–12 strikes above & below ATM, default 12)
Successful Response (`200 OK`): Returns live MCX-style Option Chain around ATM anchored to the live underlying Futures LTP (F), with Call (CE) and Put (PE) legs fetched in a single batch broker call (FULL mode):
Summary metrics: atmStrike, pcr (Put/Call OI ratio), maxPainStrike, totalCallOi, totalPutOi, greeksSource: "black76-derived", riskFreeRate (default 0.065).
Per-leg fields: securityId, tradingSymbol, canonicalSymbol, ltp, bid, ask, volume, openInterest, change, percentChange, plus Black-76 Derived Greeks (iv %, delta, gamma, theta / day, vega). Note: Angel One SmartAPI optionGreek does not cover MCX (AB9019), so Greeks are transparently computed from live market prices via Black-76 commodity futures option model (greeksSource: "black76-derived"); missing market prices return null rather than fabricated Greeks.