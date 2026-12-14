# Post-Repair Validation Audit (Second Independent Audit)

## 1. Executive Summary
A second independent audit was performed against the deployed platform (`https://ai-trading.stillworks.in`) and repository, going beyond unit test passes to inspect live payloads, cost-model consistency, agent independence, ML edge statistical validity, and UI state guarantees.

## 2. New Issues Caught & Fixed in Second Audit
1. **Cost Model Discrepancy (`mcx-crude-2026-v1` vs `RiskEngine` vs `PaperBroker`)**:
   - `backtester.py` used `exchange_bps=2.6` (10× too high vs actual MCX `0.26` bps), `state.py` & `main.py` hardcoded `95.0`, and `paper_broker.py` used `0.0` when `settings.fees_configured=False`.
   - **Fixed**: Unified all 3 components on `default_mcx_cost_model()` (`exchange_bps=0.26`, `stt_bps=0.50` CTT, `stamp_duty_bps=0.10`, `sebi_turnover_bps=0.10`, `gst_bps=0.06`, `brokerage=₹20/order`, `1t` spread + `1t` slippage) and `estimate_round_trip_cost_per_lot_inr()`.
2. **20-Agent News Triple-Counting (`ag_16`, `ag_17`, `ag_18`)**:
   - All 3 agents read `news_sentiment_score` (`+2.4` total bullish weight from one headline set).
   - **Fixed**: `ag_17` now reads `geo_sentiment_score` and `ag_18` reads `oil_fund_sentiment_score`.
3. **ML `EDGE_DEMONSTRATED` False Positive**:
   - `15m` (`acc=51.72%`, `roc_auc=0.4649`, `brier=0.2682`) triggered `EDGE_DEMONSTRATED` via an `OR` threshold.
   - **Fixed**: Tightened `has_edge` in `ml_baseline.py` to require `(acc > maj_acc + 0.02) and (brier < baseline_brier - 0.005) and ((roc_auc or 0.0) > 0.52)`, restoring `NO_DEMONSTRATED_EDGE`.

## 3. Security & Execution Verification
- `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false` verified live.
- Kill switch (`HTTP 422`), stale-data `feed_freshness` block, duplicate idempotency guard, and `PaperBroker` isolation verified in `tests/integration/test_production_audit_acceptance.py` (`20 passed in 2.20s`).
