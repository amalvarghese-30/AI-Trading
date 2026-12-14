# PHASE 7 REGIME METHODOLOGY

**Method Version:** `causal-regime-v1` (`services/research/regime.py`)

## 1. Causal Design Rules
- Every bar `idx` is classified using strictly trailing observations `candles[:idx + 1]` (zero centered windows, zero future high/low/close values).
- Bars with `< 30` trailing closed bars or unclosed status return `UNKNOWN_OR_INSUFFICIENT_DATA`.
- Hysteresis (`min_persist = 3` bars) prevents label flickering between `TREND_UP`, `TREND_DOWN`, and `RANGE_BOUND`.

## 2. Live Production Regime Distribution (`CRUDEOIL 15m`, `3,625` bars)
Executed via async job `regime_analysis` (`SUCCEEDED`, `9,262ms`):
- **Current Regime (`2026-12-14T14:30:00+05:30`):** `LOW_VOLATILITY_COMPRESSION` (`confidence: 0.5617`, `vol_ratio: 0.561`, `efficiency_20: 0.0991`)
- **Observed Regimes Include:** `RANGE_BOUND`, `LOW_VOLATILITY_COMPRESSION` (`377` bars, `10.4%`, median duration `8.0` bars), `HIGH_VOLATILITY` (`301` bars, `8.3%`, median duration `22.0` bars), `BREAKOUT_TRANSITION` (`61` bars, `1.68%`, median duration `4.0` bars).
- **Locally Tested Invariant:** Appending 40 synthetic extreme future bars did not alter any historical label `0..59` (`test_gate2_causal_regime_has_zero_future_leakage`).
