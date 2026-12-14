# Root Cause Analysis & Remediation Log

## RC-1: Repeated `Decision = NO_TRADE | Risk = PASS` Banner
- **Root Cause**: `apps/api/state.py` (`run_research_cycle`) unconditionally constructed a `BUY` `RiskContext` and ran `risk_engine.evaluate()` even when `decision == NO_TRADE`. Meanwhile, `App.tsx` lacked `run_id` tracking and async sequence guards.
- **Fix**: Added unique `run_id`, `started_at`, `completed_at`, `market_snapshot_id`, `news_snapshot_id`, `llm_request_id`, `execution_status`, and `risk_status = "NOT_EVALUATED"` when `decision == NO_TRADE`. Added `runSeqRef` in `App.tsx`.

## RC-2: Empty MCX Options Chain (`legs: []`)
- **Root Cause**: Upstream `https://mcx.stillworks.in/api/v1/options/chain/CRUDEOIL` returns strikes under `chain: [{strikePrice, CE: {...}, PE: {...}}]` and `underlying: {ltp, dataStatus}`, whereas `McxClient.options_chain()` read `raw.get("legs")` and `raw.get("underlyingLtp")`.
- **Fix**: Updated `packages/integrations/mcx/client.py` to parse `raw["chain"]` (`CE`/`PE` objects, `theta`, `strikePrice`, `underlying.ltp`, `underlying.dataStatus`) while preserving `legs` compatibility. Added empty/error UI states in `App.tsx`.

## RC-3: `ag_09` (`open_interest`) Abstention & Consensus Dilution
- **Root Cause**: Upstream MCX futures candles/quotes return `open_interest: null`; `consensus.py` divided unweighted votes by 20 despite 6 context/veto agents always returning `NEUTRAL` and correlated trend agents double-counting.
- **Fix**: Added live options-chain total OI fallback (`_prev_options_total_oi`) in `apps/api/state.py`, documented per-agent weights (`DEFAULT_AGENT_WEIGHTS`) and explicit counts/thresholds in `consensus.py`, and directional news sentiment scoring in `personas.py`.

## RC-4: Quant Lab Missing Cost Model, Diagnostics & Net PnL Honesty
- **Root Cause**: `/api/quant/backtest` used `CostModel(configured=False)` yet emitted `net_pnl_inr`, and `run_backtest()` lacked a diagnostic funnel and conservative intra-bar stop/target collision handling.
- **Fix**: Added `default_mcx_cost_model()` (`mcx-crude-2026-v1`), `diagnostics` funnel, conservative stop-first collision rule, and `unavailable_metrics=["net_pnl_inr"]` when `costs.configured=False`.

## RC-5: ML Baseline Unclear Edge & Calibration
- **Root Cause**: `LogisticDirectionModel` lacked walk-forward OOS classification metrics and baseline comparison.
- **Fix**: Added `evaluate_walk_forward()` in `services/strategies/ml_baseline.py` computing accuracy, balanced accuracy, precision, recall, F1, ROC-AUC, Brier score, log loss, confusion matrix, calibration curve, and `NO_DEMONSTRATED_EDGE` / `EDGE_DEMONSTRATED` status.

## RC-6: News Duplication & Unrelated Wildfire Alerts
- **Root Cause**: `NewsArchive.build_event_from_docs()` only deduplicated by exact URL/hash and tagged all items identically.
- **Fix**: Added Jaccard headline semantic deduplication (grouping corroborating articles under one `NewsEvent`), `is_crude_relevant()` commodity tagging, and `relevant_only=True` filtering in `run_research_cycle()`.
