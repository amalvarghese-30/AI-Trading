# Agent Incremental Attribution Report (`attr_01M9SSAAGYDWB39RKFZPFF8QYR`)

- **Dataset**: `CRUDEOIL` `15m`, `458` evaluated closed bars (`2026-12-01` to `2026-12-14`), `100` BBL/lot.
- **Baseline Ensemble Gross PnL**: `+₹33,900.00` (research-only; before `mcx-crude-2026-v1` costs).
- **Methodology (`services/research/lab.py:run_agent_attribution`)**: Leave-one-agent-out ablation across all 20 deterministic agents (`ag_01..ag_20`), classifying each as `POSITIVE_CONTRIBUTOR`, `NEUTRAL_CONTRIBUTOR`, `REDUNDANT_CONTRIBUTOR`, `NEGATIVE_CONTRIBUTOR`, or `INSUFFICIENT_OBSERVATIONS`.
- **Policy**: Production weights (`DEFAULT_AGENT_WEIGHTS`) are preserved unchanged until `>= 2,000` `15m` bars are accumulated.
