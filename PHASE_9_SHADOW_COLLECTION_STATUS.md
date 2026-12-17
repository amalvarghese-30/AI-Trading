# Phase 9 — Shadow Collection Status

## 1. Configuration & Safety
- **Observer Enabled:** `SHADOW_OBSERVER_ENABLED=true` (interval `900s`, observe-only `risk_verdict="SHADOW_ONLY"`, zero broker/PaperBroker calls).
- **Reconciler Enabled:** Scheduled `reconcile_shadow_outcomes()` (`900s` interval, exact verified `security_id` closed-candle matching only).
- **Readiness Thresholds (Unchanged):** `60` distinct IST sessions and `100` non-overlapping reconciled outcomes.

## 2. Current Production Observation State
- **Deployment Window:** `2026-12-18 01:30–01:42 IST` (MCX session closed `23:55–09:00 IST`).
- **Observer Output:** `SKIPPED_SESSION_CLOSED` (`OUTSIDE_SESSION_HOURS`) — fails closed outside MCX hours as designed.
- **Reconciler Output:** `RUNNING`, `last_error=null`, `reconciled_count=0`, `open_missing_contract_id=0`, `open_unverified_contract_id=0`.
- **Gate Status:** `BLOCKED_BY_SHADOW_EVIDENCE` & `BLOCKED_BY_DATA_AVAILABILITY` remain in force until live MCX sessions accumulate >= 60 distinct IST sessions and >= 100 non-overlapping outcomes across multiple expiries.
