# PHASE 7 PAPER AND SHADOW REPORT

## 1. Safety Invariants (Observed Production State)
- `TRADING_MODE`: `PAPER`
- `LIVE_TRADING_ENABLED`: `False`
- `PAPER_AUTO_EXECUTE`: `False`
- `TICK_RECORDER_ENABLED`: `False`
- `OPTIONS_COLLECTOR_ENABLED`: `False` (`2` persisted pilot snapshots)
- **Live Broker Orders Placed:** `0` (no live broker order path exists)

## 2. Shadow Decision Ledger (`shadow_decisions`)
- **Production Record (`shd_01M9T0PBFPC6XVGN3SHDKT2XCG`):** `CRUDEOIL 15m`, `regime: RANGE_BOUND`, `direction: NO_TRADE`, `status: ABSTAINED`, `no_trade_reason: "Phase 7 controlled shadow verification"`.
- **Outcome Reconciliation:** Tested in `test_gate6_shadow_ledger_and_gate7_api` (`reconcile_shadow_outcomes` attaches `outcome_at > feature_cutoff_at` using `mcx-crude-2026-v1` costs without look-ahead).
