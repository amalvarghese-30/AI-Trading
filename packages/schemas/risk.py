"""Deterministic risk contract (prompt section 12).

The risk engine is an independent, versioned, deterministic gate. It rejects by
default when any required check is missing or uncertain. No LLM output can
override a ``BLOCK``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from packages.common import timeutil
from packages.common.ids import new_id
from packages.schemas.common import StrictModel
from packages.schemas.enums import SCHEMA_VERSION, OrderSide, RiskVerdict

#: Every named rule the gate can evaluate. New rules must be added here so the
#: config surface, tests and dashboard stay in sync.
RISK_RULE_IDS: tuple[str, ...] = (
    "feed_freshness",
    "data_authenticity",
    "contract_validity",
    "contract_not_expiring",
    "exchange_session",
    "trading_calendar",
    "instrument_allowlist",
    "strategy_allowlist",
    "kill_switch",
    "duplicate_order_guard",
    "broker_health",
    "order_rate_cap",
    "entry_stop_target_validity",
    "reward_risk_threshold",
    "lot_and_tick_rounding",
    "price_band_check",
    "spread_liquidity",
    "estimated_slippage",
    "max_risk_per_trade",
    "max_lots_per_order",
    "daily_loss_limit",
    "weekly_loss_limit",
    "max_open_positions",
    "max_gross_exposure",
    "available_funds",
    "pending_order_exposure",
    "event_pause_window",
    "capital_configured",
    "risk_budget_positive",
)


class RiskCheck(StrictModel):
    rule_id: str
    passed: bool
    verdict_if_failed: Literal["BLOCK", "REVIEW_REQUIRED"] = "BLOCK"
    observed: Any = None
    threshold: Any = None
    message: str
    blocking: bool = True


class RiskPolicy(StrictModel):
    """Explicit, versioned risk policy. No guessed capital or size defaults."""

    policy_version: str = "1.0.0"
    capital_inr: float | None = None
    max_risk_per_trade_inr: float | None = None
    max_daily_loss_inr: float | None = None
    max_weekly_loss_inr: float | None = None
    max_open_positions: int | None = None
    max_lots_per_order: int | None = None
    max_gross_exposure_inr: float | None = None
    min_reward_risk_ratio: float | None = None
    max_spread_ticks: float | None = None
    max_data_age_seconds: int = 15
    max_orders_per_minute: int = 6
    approved_instruments: list[str] = Field(default_factory=lambda: ["CRUDEOIL", "CRUDEOILM"])
    approved_strategies: list[str] = Field(default_factory=list)
    order_type_allowlist: list[str] = Field(default_factory=lambda: ["LIMIT"])
    event_pause_windows: list[dict[str, Any]] = Field(default_factory=list)
    min_contract_days_to_expiry: int = 1
    config_fingerprint: str | None = None

    @model_validator(mode="after")
    def _positive_limits(self) -> RiskPolicy:
        for label in (
            "capital_inr",
            "max_risk_per_trade_inr",
            "max_daily_loss_inr",
            "max_weekly_loss_inr",
            "max_gross_exposure_inr",
        ):
            value = getattr(self, label)
            if value is not None and value < 0:
                raise ValueError(f"{label} cannot be negative")
        if self.max_open_positions is not None and self.max_open_positions < 0:
            raise ValueError("max_open_positions cannot be negative")
        if self.max_lots_per_order is not None and self.max_lots_per_order < 0:
            raise ValueError("max_lots_per_order cannot be negative")
        return self

    def is_fully_configured(self) -> bool:
        return bool(
            self.capital_inr
            and self.max_risk_per_trade_inr
            and self.max_daily_loss_inr
            and self.max_lots_per_order is not None
            and self.max_open_positions is not None
        )


class OrderSizing(StrictModel):
    """Deterministic position sizing result.

    ``lots`` is ``0`` whenever sizing is not possible. ``None`` is not used for
    ``lots`` so downstream code cannot accidentally treat "unknown" as "any".
    """

    lots: int = 0
    risk_per_lot_inr: float | None = None
    max_trade_risk_inr: float | None = None
    remaining_daily_risk_inr: float | None = None
    available_risk_budget_inr: float | None = None
    binding_constraint: str | None = None
    reasons: list[str] = Field(default_factory=list)


class RiskContext(StrictModel):
    """Everything the gate observed. Persisted with the decision for replay."""

    as_of: datetime = Field(default_factory=timeutil.now_utc)
    instrument: str
    canonical_symbol: str
    security_id: str
    expiry: str
    expiry_date_iso: str | None = None
    side: OrderSide
    data_status: str
    data_age_seconds: float | None = None
    is_authentic_market_data: bool = False
    market_snapshot_id: str | None = None
    reference_price: float | None = None
    bid: float | None = None
    ask: float | None = None
    spread_ticks: float | None = None
    proposed_stop: float | None = None
    proposed_target: float | None = None
    open_positions: int = 0
    pending_orders: int = 0
    gross_exposure_inr: float = 0.0
    realized_pnl_today_inr: float = 0.0
    realized_pnl_week_inr: float = 0.0
    available_funds_inr: float | None = None
    orders_last_minute: int = 0
    duplicate_fingerprint: str | None = None
    kill_switch_active: bool = False
    session_open: bool | None = None
    session_phase: str | None = None
    days_to_expiry: int | None = None
    event_pause_active: bool = False
    event_pause_reason: str | None = None
    broker_healthy: bool | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class RiskDecision(StrictModel):
    schema_version: str = SCHEMA_VERSION
    risk_decision_id: str = Field(default_factory=lambda: new_id("rsk"))
    verdict: RiskVerdict
    instrument: str
    side: OrderSide | None = None
    strategy_id: str | None = None
    agent_ids: list[str] = Field(default_factory=list)
    decision_id: str | None = None
    trade_proposal_id: str | None = None

    checks: list[RiskCheck] = Field(default_factory=list)
    failed_rules: list[str] = Field(default_factory=list)
    review_rules: list[str] = Field(default_factory=list)
    reason: str
    sizing: OrderSizing = Field(default_factory=OrderSizing)
    context: RiskContext | None = None
    policy_version: str = "1.0.0"
    config_fingerprint: str | None = None
    engine_version: str = "1.0.0"
    evaluated_at: datetime = Field(default_factory=timeutil.now_utc)
    #: False whenever the market data was not authentic live data (fixture or
    #: synthetic). Live execution is impossible in that case.
    authentic_market_data: bool = False
    is_simulation: bool = False

    @model_validator(mode="after")
    def _verdict_consistency(self) -> RiskDecision:
        if self.verdict is RiskVerdict.PASS and self.failed_rules:
            raise ValueError("PASS verdict cannot have failed rules")
        if self.verdict is RiskVerdict.BLOCK and self.sizing.lots != 0:
            raise ValueError("BLOCK verdict must size zero lots")
        return self

    @property
    def is_pass(self) -> bool:
        return self.verdict is RiskVerdict.PASS


class TradeProposal(StrictModel):
    """A deterministic, reviewable trade proposal produced after the risk gate."""

    trade_proposal_id: str = Field(default_factory=lambda: new_id("tprop"))
    decision_id: str | None = None
    risk_decision_id: str | None = None
    instrument: str
    canonical_symbol: str
    security_id: str
    expiry: str
    side: OrderSide
    lots: int
    order_type: str = "LIMIT"
    limit_price: float | None = None
    proposed_reference_price: float | None = None
    stop_price: float | None = None
    target_price: float | None = None
    estimated_risk_inr: float | None = None
    estimated_cost_inr: float | None = None
    strategy_id: str | None = None
    agent_ids: list[str] = Field(default_factory=list)
    market_snapshot_id: str | None = None
    created_at: datetime = Field(default_factory=timeutil.now_utc)
    simulated_data: bool = False
    notes: list[str] = Field(default_factory=list)
