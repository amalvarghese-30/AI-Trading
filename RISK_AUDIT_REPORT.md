# Risk & Capital Protection Audit Report

- **Capital Configuration (`packages/common/settings.py`, `services/risk_engine/engine.py`)**:
  - Total Capital: `₹100,000` (explicitly configured via `RISK_CAPITAL_INR`, no guessed defaults).
  - Rule 01 (Half Capital): `₹50,000` active trading / `₹50,000` locked backup.
  - Rule 02 (Max Daily Loss): 2% of active = `₹1,000` ("Screen Off" lockout when reached).
  - Rule 03 (Position Sizing): `lots = floor(budget / (stop_distance * contract.multiplier + estimated_round_trip_cost_per_lot_inr))`.
    - For `CRUDEOIL` (`100` BBL/lot): a `9`-point stop (`₹900`) + `₹95` round-trip MCX cost & slippage = `₹995 <= ₹1,000` -> sizes **1 lot** cleanly.
  - Rule 04 (Min Risk:Reward): `1:3.0` (`9` pt stop / `27` pt target).
- **Hard Boundaries**:
  - `NO_TRADE` decisions are marked `risk_status="NOT_EVALUATED"` (never falsely reported as `PASS`).
  - Stale or disconnected market data (`DataStatus.STALE` / `UNAVAILABLE`) fails `feed_freshness` and blocks orders (`BLOCK`).
  - Kill switch (`kill_switch_enabled=True`) immediately blocks all new `PaperBroker` / `RiskEngine` submissions (`HTTP 422`).
  - Live broker execution remains disabled (`trading_mode="PAPER"`, `live_trading_enabled=False`).
