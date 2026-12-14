# HISTORICAL CONTRACT COVERAGE REPORT — PHASE 5

**Measured On:** `https://ai-trading.stillworks.in` (`/api/history/coverage`) on `2026-12-14T09:02:20Z`

## 1. Live Database Coverage Summary
| Instrument | Timeframe | Valid Closed Bars | Actual Start (UTC) | Actual End (UTC) | Calendar Span (Days) | Readiness Tier | 2,000-Bar Milestone |
|------------|-----------|------------------:|--------------------|------------------|---------------------:|----------------|---------------------|
| `CRUDEOIL` | `15m` | **3,625** | `2026-09-15T09:00:00+00:00` | `2026-12-14T08:30:00+00:00` | `90.0` | `WALK_FORWARD_RESEARCH` | `true` |
| `CRUDEOILM` | `15m` | **2,408** | `2026-10-15T09:00:00+00:00` | `2026-12-14T08:30:00+00:00` | `60.0` | `WALK_FORWARD_RESEARCH` | `true` |
| `CRUDEOIL` | `1h` | **1,235** | `2026-08-17T03:30:00+00:00` | `2026-12-14T07:30:00+00:00` | `119.2` | `INITIAL_EXPLORATION` | `false` |
| `CRUDEOIL` | `1d` | **258** | `2025-12-14T18:30:00+00:00` | `2026-12-10T18:30:00+00:00` | `361.0` | `DATA_ACCUMULATING` | `false` |

## 2. Backfill Execution Evidence
- `CRUDEOIL 15m (90d)` (`job_01M9SW3Q606C9WN0AMQRTP2WQ0`): `records_received=3,626`, `records_inserted=3,625`, `invalid_records=1`, `duplicates_detected=0`.
- `CRUDEOILM 15m (90d)` (`job_01M9SW4R8KWA6B1HVZVJRQPW4T`): `records_received=2,409`, `records_inserted=2,408`, `invalid_records=1`, `duplicates_detected=0` (provider retention boundary reached at `2026-10-15`).
- `CRUDEOIL 1h (120d)` (`job_01M9SW628K4KY0R1NFCKKJKAE7`): `records_received=1,236`, `records_inserted=1,235`, `invalid_records=1`.
- `CRUDEOIL 1d (730d)` (`job_01M9SW6A8QEE3GTK90GFJVRMAJ`): `records_received=259`, `records_inserted=258`, `invalid_records=1`, covering `361.0` calendar days.

## 3. Honesty & Provenance Notes
- Every stored bar retains `instrument`, `contract_id`, `timeframe`, `timestamp`, `source_provider`, and `data_status`.
- Calendar span is computed directly from stored timestamps (`actual_start` to `actual_end`) and displayed in `Asia/Kolkata` in the dashboard.
- `3,625` 15m bars cover `90.0` calendar days (~3 months), not 6 months; both bar count and calendar span are always reported side by side.
