# Deterministic Risk Policy

The Risk Engine (`services/risk_engine/engine.py`) is an independent, deterministic gate that cannot be overridden by any LLM or trader agent.

## Core 4-Rule Capital Protection Framework
1. **Rule 01 — Trade With Only Half (`risk_use_half_capital_rule=true`)**: Total capital is split 50% active trading capital and 50% locked backup capital ("don't touch it"). E.g. ₹1,00,000 total → ₹50,000 active, ₹50,000 locked backup.
2. **Rule 02 — Max Daily Loss = 2% of Active Half + "Screen Off" Lockout**: Maximum daily loss is 2% of active trading capital (e.g. 2% of ₹50,000 = ₹1,000). Once today's realized loss hits `-max_daily_loss_inr`, **"Screen Off"** engages and all new entries are blocked for the rest of the day.
3. **Rule 03 — Deterministic Position Sizing**:
   `quantity = Daily Loss / Stop Loss Points` → for MCX futures:
   `lots = floor(min(max_trade_risk, remaining_daily_risk, available_risk_budget) / (abs(entry - stop) * contract_multiplier + estimated_round_trip_cost_per_lot))`
   (e.g. ₹1,000 ÷ 10 points = 100 barrels = 1 lot `CRUDEOIL` or 10 lots `CRUDEOILM`).
4. **Rule 04 — Minimum Risk : Reward = 1 : 3**: `risk_min_reward_risk_ratio = 3.0`. Proposals without a target or with R:R < 3.0 are blocked.

## Additional Mandatory Checks
- **Kill Switch**: Global `kill_switch_enabled` blocks all new entries immediately.
- **Operating Mode**: `RESEARCH_ONLY` blocks all orders; `LIVE_*` blocked unless explicitly enabled and approved.
- **Data Freshness**: Only `LIVE` market data qualifies for real-time proposals (`SIMULATED` allowed in `PAPER` mode only when `risk_allow_simulated_data_for_paper=true` and clearly tagged).
- **Contract Validity**: Active `security_id`, non-expired `expiry_date`, verified `contract_size_barrels` and `tick_size_inr`.
- **Explicit Capital & Risk Limits**: If `risk_capital_inr` is `None`, the engine refuses to size (`lots = 0`, `BLOCK`).
- **Exposure, Spread & Idempotency**: Enforces max open positions, max lots per order, max gross exposure, max spread ticks, and duplicate-order idempotency keys.
