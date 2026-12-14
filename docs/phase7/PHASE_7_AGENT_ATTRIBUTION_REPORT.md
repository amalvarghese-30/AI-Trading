# PHASE 7 AGENT ATTRIBUTION REPORT

**Job:** `agent_independence_analysis` (`attr_01M9T0TF89DBFSKVAK1X358BDS`, `SUCCEEDED` in `2,742ms`)

## 1. Observed Production Summary (`CRUDEOIL 15m`, `sample_size = 259`)
- **Baseline Ensemble:** `129` trades, `baseline_ensemble_pnl_inr: 4100.0` (exploratory 259-bar window)
- **Sample Agent Outputs:**
  - `ag_01` (`trend_follower`, weight `0.6`): `89` bullish / `124` bearish / `46` neutral, `directional_accuracy: 0.4319`, `gross_expectancy_inr: -93.43`, `profit_factor: 0.886`
  - `ag_02` (`mean_reversion`, weight `1.0`): `44` bullish / `4` bearish / `211` neutral, `directional_accuracy: 0.5208`
- **Governance:** `no_auto_weight_changes: true`. Production weights remain unchanged; 259 bars is insufficient for permanent weight reallocation.
