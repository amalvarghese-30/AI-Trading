# Phase 9 — Provider Capability and Feed Status

## 1. Market Data Provider (`mcx.stillworks.in` / Angel One SmartAPI)
| Capability | Status | Evidence / Notes |
|---|---|---|
| Realtime WebSocket (`wss://mcx.stillworks.in/ws/v1/market`) | `SUPPORTED_AND_VERIFIED` | Connected (`websocket_state=CONNECTED`), 15 subscriptions, `McxWebSocketClient` active in worker |
| REST Quotes & 5-Level Market Depth | `SUPPORTED_AND_VERIFIED` | `CRUDEOIL` & `CRUDEOILM` quotes + depth verified (`STALE` only when MCX session closed 23:55–09:00 IST) |
| Active Contracts & Expiries | `SUPPORTED_AND_VERIFIED` | `CRUDEOIL@2026-12-18` (`576264`), `CRUDEOILM@2026-12-18` (`576265`), 10 expiries through `2028-03-20` |
| Historical Candles (Active Contract) | `SUPPORTED_AND_VERIFIED` | `1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `1h`, `1d` supported; scheduled backfill added 509 bars (`9,065 -> 9,574`) |
| Current Options Chain Snapshot + Greeks/IV | `SUPPORTED_AND_VERIFIED` | 50 legs each for `CRUDEOIL` & `CRUDEOILM`; `OptionsSnapshotCollector` enabled (session-gated Mon–Fri 09:00–23:55 IST) |
| Historical Trades Archive | `UNAVAILABLE_BY_PROVIDER` | Upstream `historicalTradesSupported=False` |
| Historical Expired-Contract Backfill | `UNAVAILABLE_BY_PROVIDER` | Upstream returns active-contract history only; prospective capture active |
| Historical Options Chain Backfill | `UNAVAILABLE_BY_PROVIDER` | Prospective snapshot collection only |

## 2. LLM Provider (`deepseek` / `deepseek-chat`)
- **Status:** `SUPPORTED_AND_VERIFIED` (`LLM_ENABLED=true`, `LLM_PROVIDER=deepseek`, `LLM_MODEL=deepseek-chat`).
- **Role:** Decision-support explainer/veto only; never bypasses RiskEngine or places orders.
