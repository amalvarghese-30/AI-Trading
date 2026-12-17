# PHASE 8 MULTI-EXPIRY DATA COVERAGE REPORT

**Status:** `BLOCKED_BY_PROVIDER` (historical expired contracts unavailable from `mcx.stillworks.in`)

## 1. Live Provider Probe (`https://mcx.stillworks.in`)
- `GET /api/v1/contracts/active`: `CRUDEOIL@2026-12-18:576264`, `CRUDEOILM@2026-12-18:576265`.
- `GET /api/v1/contracts/expiries`: returns only active/future expiries (`2026-12-18` through `2028-03-20`). Zero expired historical futures security IDs are exposed.

## 2. Current Coverage & Readiness Tier (`multi_expiry_readiness_report`)
| Series | Bars | Distinct Expiries | Readiness Tier | Cross-Expiry Status |
|---|---:|---:|---|---|
| `CRUDEOIL 15m` | `3,625` | `1` (`CRUDEOIL@2026-12-18:576264`) | `SINGLE_CONTRACT_EXPLORATION` | `BLOCKED_BY_DATA_AVAILABILITY` |
| `CRUDEOILM 15m` | `3,627` | `1` (`CRUDEOILM@2026-12-18:576265`) | `SINGLE_CONTRACT_EXPLORATION` | `BLOCKED_BY_DATA_AVAILABILITY` |
| `CRUDEOIL 1h` | `1,235` | `1` | `SINGLE_CONTRACT_EXPLORATION` | `BLOCKED_BY_DATA_AVAILABILITY` |
| `CRUDEOIL 1d` | `515` | `1` | `SINGLE_CONTRACT_EXPLORATION` | `BLOCKED_BY_DATA_AVAILABILITY` |

## 3. Locally Tested Multi-Expiry Capability
`test_gate1_and_gate2_multi_expiry_and_calendar_roll` (`PASSED`) verified readiness tier transitions and manifest generation (`GET /api/research/datasets/coverage`).
