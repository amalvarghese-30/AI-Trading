# PHASE 7 STRATEGY VALIDATION REPORT

**Job:** `regime_strategy_evaluation` (`SUCCEEDED` in `114,335ms` on `stillworks-trading-worker-1`)

## 1. Chronological Split & Controls
- **Instrument / Timeframe:** `CRUDEOIL 15m` (`3,625` bars)
- **Train Split:** `2026-09-15T09:30:00Z` → `2026-11-09T05:30:00Z` (`2,175` bars)
- **Embargo:** `4` bars between Train/Validation and Validation/Holdout
- **Validation Split:** `2026-11-09T06:45:00Z` → `2026-11-26T07:45:00Z` (`721` bars)
- **Untouched Holdout Split:** `2026-11-26T09:00:00Z` → `2026-12-14T09:00:00Z` (`721` bars)
- **Cost Schedule:** `mcx-crude-2026-v1` (verified that `use_cost_model=False` returns `COSTS_UNCONFIGURED` and `net_pnl_inr: null`)
- **Classification:** `EXPLORATORY` (`hypothesis_count: 11`, `no_auto_promotion: true`)

## 2. Governance Conclusion
No strategy is promoted to production or assigned increased weights. Multiple-testing caveats apply across the 11 evaluated strategy/cost-stress hypotheses (`1.0x`, `1.5x`, `2.0x` cost multipliers).
