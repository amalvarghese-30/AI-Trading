"""Research, backtesting, simulation and model-governance contracts.

Every reported metric must carry its sample size, period, cost assumption and
data-quality status. No metric exists without a sample count.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import Field, model_validator

from packages.common import timeutil
from packages.common.ids import new_id
from packages.schemas.common import StrictModel
from packages.schemas.enums import SCHEMA_VERSION, ModelStage, PromotionStatus, Timeframe


class CostModel(StrictModel):
    """Explicit cost assumptions. ``configured=False`` means costs are unknown."""

    configured: bool = False
    cost_schedule_version: str | None = None
    brokerage_per_order_inr: float | None = None
    brokerage_bps: float | None = None
    exchange_bps: float | None = None
    gst_bps: float | None = None
    stt_bps: float | None = None
    stamp_duty_bps: float | None = None
    sebi_turnover_bps: float | None = None
    spread_ticks: float = 1.0
    slippage_ticks: float = 1.0
    latency_ms: int = 250
    partial_fill_enabled: bool = True
    notes: list[str] = Field(default_factory=list)


class BacktestConfig(StrictModel):
    run_label: str
    strategy_id: str
    strategy_version: str = "1.0.0"
    instrument: str = "CRUDEOIL"
    canonical_symbol: str | None = None
    timeframe: Timeframe = Timeframe.M15
    start_date: date | None = None
    end_date: date | None = None
    initial_capital_inr: float | None = None
    risk_per_trade_inr: float | None = None
    costs: CostModel = Field(default_factory=CostModel)
    seed: int | None = 7
    #: Bar-close signals may only execute at the next bar open; this must be True.
    execute_next_bar: bool = True
    walk_forward: bool = False
    train_bars: int | None = None
    validation_bars: int | None = None
    embargo_bars: int = 0
    data_source_label: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class TradeRecord(StrictModel):
    trade_id: str = Field(default_factory=lambda: new_id("trd"))
    instrument: str
    side: str
    lots: int
    entry_time: datetime
    entry_price: float
    exit_time: datetime | None = None
    exit_price: float | None = None
    exit_reason: str | None = None
    gross_pnl_inr: float | None = None
    costs_inr: float | None = None
    net_pnl_inr: float | None = None
    mae_inr: float | None = None
    mfe_inr: float | None = None
    holding_minutes: float | None = None
    strategy_id: str | None = None
    agent_ids: list[str] = Field(default_factory=list)
    market_regime: str | None = None
    slippage_ticks: float | None = None
    partial_fills: int = 0
    simulated_data: bool = False


class MetricValue(StrictModel):
    """A metric is never a bare number -- it carries its provenance."""

    name: str
    value: float | None
    unit: str | None = None
    sample_size: int = 0
    period_start: datetime | None = None
    period_end: datetime | None = None
    costs_included: bool = False
    data_quality_status: str = "UNAVAILABLE"
    notes: list[str] = Field(default_factory=list)


class MetricsBundle(StrictModel):
    trade_count: int = 0
    metrics: list[MetricValue] = Field(default_factory=list)
    unavailable_metrics: list[str] = Field(default_factory=list)
    cost_model_configured: bool = False
    data_source_label: str | None = None
    is_simulation: bool = True

    def get(self, name: str) -> MetricValue | None:
        for metric in self.metrics:
            if metric.name == name:
                return metric
        return None

    def as_map(self) -> dict[str, float | None]:
        return {m.name: m.value for m in self.metrics}


class EquityPoint(StrictModel):
    at: datetime
    equity_inr: float
    drawdown_inr: float | None = None


class BacktestResult(StrictModel):
    schema_version: str = SCHEMA_VERSION
    run_id: str = Field(default_factory=lambda: new_id("bt"))
    config: BacktestConfig
    status: str = "COMPLETED"
    started_at: datetime = Field(default_factory=timeutil.now_utc)
    finished_at: datetime | None = None
    engine: str = "stillworks-event-backtester"
    engine_version: str = "1.0.0"
    data_hash: str | None = None
    code_version: str | None = None
    environment: dict[str, str] = Field(default_factory=dict)
    trades: list[TradeRecord] = Field(default_factory=list)
    equity_curve: list[EquityPoint] = Field(default_factory=list)
    metrics: MetricsBundle = Field(default_factory=MetricsBundle)
    warnings: list[str] = Field(default_factory=list)
    diagnostics: dict[str, Any] = Field(default_factory=dict)
    leakage_checks_passed: bool | None = None

    @model_validator(mode="after")
    def _no_execution_without_cost_disclosure(self) -> BacktestResult:
        if self.status == "COMPLETED" and not self.config.costs.configured:
            if not any("cost" in w.lower() for w in self.warnings):
                raise ValueError(
                    "completed backtest must warn that the cost model is unconfigured"
                )
        return self


class SimulationConfig(StrictModel):
    sim_label: str
    strategy_id: str
    instrument: str = "CRUDEOIL"
    entry_price: float
    stop_price: float
    target_price: float
    horizon_bars: int = 16
    paths: int = 2_000
    seed: int = 7
    method: str = "block_bootstrap_returns"
    block_size: int = 5
    historical_sample_size: int = 0
    regime_aware: bool = True
    jump_probability: float = 0.0
    slippage_ticks: float = 1.0
    spread_ticks: float = 1.0
    contract_size_barrels: float = 100.0
    tick_size: float = 1.0
    lots: int = 1
    data_source_label: str | None = None
    notes: list[str] = Field(default_factory=list)


class SimulationOutcome(StrictModel):
    sim_id: str = Field(default_factory=lambda: new_id("sim"))
    config: SimulationConfig
    target_first_count: int = 0
    stop_first_count: int = 0
    neither_count: int = 0
    target_first_probability: float | None = None
    stop_first_probability: float | None = None
    expected_net_return_inr: float | None = None
    expected_shortfall_inr: float | None = None
    max_adverse_inr: float | None = None
    sensitivity: dict[str, Any] = Field(default_factory=dict)
    sample_size: int = 0
    is_calibrated_probability: bool = False
    assumptions: list[str] = Field(default_factory=list)
    computed_at: datetime = Field(default_factory=timeutil.now_utc)


class WalkForwardFold(StrictModel):
    fold_index: int
    train_start: date | None = None
    train_end: date | None = None
    validation_start: date | None = None
    validation_end: date | None = None
    embargo_bars: int = 0
    train_metric: float | None = None
    validation_metric: float | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class WalkForwardResult(StrictModel):
    run_id: str = Field(default_factory=lambda: new_id("wf"))
    strategy_id: str
    folds: list[WalkForwardFold] = Field(default_factory=list)
    aggregate_validation_metric: float | None = None
    holdout_metric: float | None = None
    holdout_untouched: bool = True
    notes: list[str] = Field(default_factory=list)
    computed_at: datetime = Field(default_factory=timeutil.now_utc)


class MLModelRecord(StrictModel):
    model_id: str = Field(default_factory=lambda: new_id("mdl"))
    name: str
    family: str
    target: str
    feature_set_version: str
    training_data_hash: str | None = None
    trained_at: datetime = Field(default_factory=timeutil.now_utc)
    stage: ModelStage = ModelStage.CANDIDATE
    metrics: MetricsBundle = Field(default_factory=MetricsBundle)
    calibration: dict[str, float] | None = None
    hyperparameters: dict[str, Any] = Field(default_factory=dict)
    artifact_path: str | None = None
    notes: list[str] = Field(default_factory=list)


class ModelPromotion(StrictModel):
    promotion_id: str = Field(default_factory=lambda: new_id("promo"))
    model_id: str
    from_stage: ModelStage
    to_stage: ModelStage
    status: PromotionStatus = PromotionStatus.PENDING
    requested_by: str | None = None
    approved_by: str | None = None
    decided_at: datetime | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)
    rollback_of: str | None = None
    created_at: datetime = Field(default_factory=timeutil.now_utc)

    @model_validator(mode="after")
    def _never_auto_promote(self) -> ModelPromotion:
        if self.status is PromotionStatus.APPROVED and not self.approved_by:
            raise ValueError("promotion approval requires an explicit approver")
        return self


class Black76Greeks(StrictModel):
    price: float | None
    iv: float | None
    delta: float | None
    gamma: float | None
    theta_per_day: float | None
    vega: float | None
    d1: float | None = None
    d2: float | None = None
    reason_unavailable: str | None = None

    @property
    def is_complete(self) -> bool:
        return all(
            v is not None
            for v in (self.price, self.iv, self.delta, self.gamma, self.theta_per_day, self.vega)
        )
