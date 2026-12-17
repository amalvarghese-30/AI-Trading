# Phase 9 — Live Data Coverage Report

## 1. Production Database Growth Verification (`stillworks_trading`)
| Table | Pre-Phase 9 | Post-Phase 9 | Delta | Provenance / Notes |
|---|---|---|---|---|
| `market_candles` | 9,065 | 9,574 | +509 | `LIVE_UPSTREAM` authentic bars (`CRUDEOIL`, `CRUDEOILM`) |
| `contracts` | 0 | 2 | +2 | `CRUDEOIL@2026-12-18` (`576264`), `CRUDEOILM@2026-12-18` (`576265`) |
| `contract_expiries` | 0 | 20 | +20 | 10 expiries each for `CRUDEOIL` & `CRUDEOILM` |
| `news_documents` | 0 | 129 | +129 | Canonical source URLs & hashes persisted |
| `news_events` | 283 | 527 | +244 | Deduplicated & sanitized events |
| `source_health` | 0 | 14 | +14 | 9 `HEALTHY`, 5 `DISABLED` |
| `options_chain_snapshots` | 2 | 2 | 0 | Market closed at deploy time (01:30 IST); resumes 09:00 IST |
| `decision_packets` | 70 | 78 | +8 | Autonomous non-executing research cycles |
| `shadow_decisions` | 1 | 1 | 0 | Session closed (`SKIPPED_SESSION_CLOSED`); resumes 09:00 IST |
| `orders` | 4 | 4 | **0** | Zero orders created by Phase 9 |

## 2. Provenance & Integrity Guarantees
- Canonical `DataMode` classification (`LIVE_UPSTREAM`, `LOCAL_CAPTURE` vs `RECORDED_FIXTURE`, `SYNTHETIC_DEMO`, `IMPORTED`) preserved.
- Isolated `prev_auth_ts_by_stream` gap diagnostics preserved.
- `NOT_MEASURABLE_FROM_NORMALIZED_TABLE` ordering status preserved.
