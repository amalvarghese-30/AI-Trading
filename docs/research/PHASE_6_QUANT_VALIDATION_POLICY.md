# PHASE 6 QUANT VALIDATION POLICY

## 1. Fair-Comparison Contract
Every strategy comparison (`compare_strategies` in `services/research/lab.py`) runs over the identical closed-candle series, identical contract multiplier (`100` for `CRUDEOIL`, `10` for `CRUDEOILM`), next-bar execution (`services/research/backtester.py`), and shared MCX cost schedule (`mcx-crude-2026-v1`).
If `use_cost_model=False` (or cost schedule is unconfigured), `sample_adequacy` is set to `COSTS_UNCONFIGURED` and `net_pnl_inr` / `expectancy_inr` are returned as `null` (never zero-filled).

## 2. Sample Adequacy Labels
| Label | Rule | Interpretation |
|-------|------|----------------|
| `INSUFFICIENT_SAMPLE` | `trade_count < 10` | Cannot support any statistical claim; exploratory only |
| `EXPLORATORY_ONLY` | `10 <= trade_count < 30` | Preliminary observation only |
| `EVALUATION_ELIGIBLE` | `trade_count >= 30` | Eligible for out-of-sample walk-forward & cost sensitivity review |
| `COSTS_UNCONFIGURED` | Cost schedule disabled/missing | Net performance unavailable |

## 3. Overfitting & Leakage Controls
- Walk-forward folds run chronologically (`purged_walk_forward_splits` with embargo gap).
- No production strategy weights or ML champion models are promoted automatically in Phase 6.
- Heavy strategy comparisons run asynchronously in `stillworks-trading-worker-1` (`max_concurrency = 1`) via `POST /api/research/jobs` (`202 Accepted`).
