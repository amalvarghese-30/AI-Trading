# PHASE 8 SHADOW OBSERVATION PROTOCOL

- **Mode:** `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`. Shadow decisions **never** invoke `PaperBroker` or live broker adapters.
- **Idempotency (`decision_key`):** Deterministic SHA-256 hash of `(instrument, security_id, timeframe, bar_timestamp, strategy_id, policy_version)` enforced via `uq_shd_decision_key` on `shadow_decisions`.
- **Non-Overlapping Groups (`overlap_group_id`):** Tracks both raw decision count and independent non-overlapping outcomes.
- **Readiness Thresholds (`GET /api/research/shadow/readiness`):**
  - `COLLECTING`: `< 10` decisions
  - `EXPLORATORY`: `>= 10` decisions
  - `EVALUATION_ELIGIBLE`: `>= 60` distinct `Asia/Kolkata` sessions AND `>= 100` non-overlapping reconciled outcomes
