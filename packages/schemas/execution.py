"""Execution, paper-broker and reconciliation contracts (prompt section 13)."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from packages.common import timeutil
from packages.common.ids import new_id
from packages.schemas.common import StrictModel
from packages.schemas.enums import OrderOrigin, OrderSide, OrderStatus, OrderType, PositionEffect, SCHEMA_VERSION


class BrokerProfile(StrictModel):
    broker: str
    account_ref: str | None = None
    origin: OrderOrigin = OrderOrigin.PAPER
    available_cash_inr: float | None = None
    margin_used_inr: float | None = None
    is_live: bool = False


class BrokerFunds(StrictModel):
    available_cash_inr: float | None = None
    margin_used_inr: float | None = None
    collateral_inr: float | None = None
    as_of: datetime = Field(default_factory=timeutil.now_utc)
    source: str = "paper"
    is_live: bool = False


class OrderRequest(StrictModel):
    """Exact, immutable order ticket.

    Any parameter change invalidates an approval because the approval binds to
    ``ticket_hash`` of these exact fields.
    """

    client_order_id: str = Field(default_factory=lambda: new_id("ord"))
    account_ref: str | None = None
    instrument: str
    canonical_symbol: str
    security_id: str
    exchange_segment: str = "MCX_COMM"
    expiry: str
    asset_class: str = "option"
    option_type: str | None = None
    strike_inr: float | None = None
    trading_symbol: str | None = None
    position_effect: PositionEffect | None = None
    units_per_lot: int | None = None
    total_units: int | None = None
    tick_size_inr: float | None = None
    exit_trigger: str | None = None
    side: OrderSide
    order_type: OrderType = OrderType.LIMIT
    lots: int = Field(gt=0)
    limit_price: float | None = None
    trigger_price: float | None = None
    validity: str = "DAY"
    product: str = "NRML"
    reference_price: float | None = None
    stop_price: float | None = None
    target_price: float | None = None
    idempotency_key: str | None = None
    origin: OrderOrigin = OrderOrigin.PAPER
    trade_proposal_id: str | None = None
    risk_decision_id: str | None = None
    created_at: datetime = Field(default_factory=timeutil.now_utc)

    @model_validator(mode="after")
    def _requires_pricing(self) -> OrderRequest:
        if self.order_type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("LIMIT orders require limit_price")
        if self.limit_price is not None and self.limit_price <= 0:
            raise ValueError("limit_price must be positive")
        return self

    def ticket_hash(self) -> str:
        """Stable hash of the exact order parameters that need approval."""

        payload = "|".join(
            [
                str(self.account_ref or ""),
                self.instrument,
                self.canonical_symbol,
                self.security_id,
                self.exchange_segment,
                self.expiry,
                self.asset_class,
                str(self.option_type or ""),
                f"{self.strike_inr:.2f}" if self.strike_inr is not None else "",
                str(self.position_effect or ""),
                str(self.side),
                str(self.order_type),
                str(self.lots),
                f"{self.limit_price:.4f}" if self.limit_price is not None else "",
                f"{self.trigger_price:.4f}" if self.trigger_price is not None else "",
                self.validity,
                self.product,
            ]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class ApprovalRecord(StrictModel):
    approval_id: str = Field(default_factory=lambda: new_id("apr"))
    client_order_id: str
    ticket_hash: str
    approved_by: str
    approved_at: datetime = Field(default_factory=timeutil.now_utc)
    note: str | None = None
    #: Full immutable snapshot of the ticket at approval time.
    ticket_snapshot: dict[str, Any] = Field(default_factory=dict)


class OrderEventRecord(StrictModel):
    event_id: str = Field(default_factory=lambda: new_id("oev"))
    client_order_id: str
    event_type: str
    status: OrderStatus
    exchange_order_id: str | None = None
    at: datetime = Field(default_factory=timeutil.now_utc)
    payload: dict[str, Any] = Field(default_factory=dict)
    source: str = "paper_broker"


class OrderRecord(StrictModel):
    schema_version: str = SCHEMA_VERSION
    client_order_id: str
    exchange_order_id: str | None = None
    instrument: str
    canonical_symbol: str
    security_id: str
    expiry: str = ""
    asset_class: str = "option"
    option_type: str | None = None
    strike_inr: float | None = None
    trading_symbol: str | None = None
    position_effect: PositionEffect | None = None
    units_per_lot: int | None = None
    tick_size_inr: float | None = None
    fees_inr: float = 0.0
    exit_trigger: str | None = None
    side: OrderSide
    order_type: OrderType
    lots: int
    ordered_lots: int
    limit_price: float | None = None
    reference_price: float | None = None
    stop_price: float | None = None
    target_price: float | None = None
    status: OrderStatus
    origin: OrderOrigin = OrderOrigin.PAPER
    idempotency_key: str | None = None
    risk_decision_id: str | None = None
    submitted_at: datetime | None = None
    acknowledged_at: datetime | None = None
    completed_at: datetime | None = None
    filled_lots: int = 0
    average_fill_price: float | None = None
    reject_reason: str | None = None
    events: list[OrderEventRecord] = Field(default_factory=list)

    @property
    def is_open(self) -> bool:
        return self.status in {
            OrderStatus.SUBMITTED,
            OrderStatus.ACKNOWLEDGED,
            OrderStatus.PARTIALLY_FILLED,
        }


class FillRecord(StrictModel):
    fill_id: str = Field(default_factory=lambda: new_id("fill"))
    client_order_id: str
    exchange_order_id: str | None = None
    instrument: str
    security_id: str
    canonical_symbol: str | None = None
    trading_symbol: str | None = None
    option_type: str | None = None
    strike_inr: float | None = None
    position_effect: PositionEffect | None = None
    side: OrderSide
    lots: int
    price: float
    fees_inr: float = 0.0
    slippage_ticks: float | None = None
    filled_at: datetime = Field(default_factory=timeutil.now_utc)
    is_partial: bool = False
    liquidity: str | None = None


class PositionRecord(StrictModel):
    position_id: str = Field(default_factory=lambda: new_id("pos"))
    instrument: str
    canonical_symbol: str
    security_id: str
    expiry: str
    asset_class: str = "option"
    option_type: str | None = None
    strike_inr: float | None = None
    trading_symbol: str | None = None
    position_effect: PositionEffect | None = None
    units_per_lot: int | None = None
    realized_pnl_inr: float = 0.0
    fees_inr: float = 0.0
    origin: OrderOrigin = OrderOrigin.PAPER
    side: OrderSide
    lots: int
    entry_average_price: float
    stop_price: float | None = None
    target_price: float | None = None
    strategy_id: str | None = None
    agent_ids: list[str] = Field(default_factory=list)
    opened_at: datetime = Field(default_factory=timeutil.now_utc)
    closed_at: datetime | None = None
    exit_average_price: float | None = None
    exit_reason: str | None = None
    status: str = "OPEN"
    market_snapshot_id: str | None = None
    trade_proposal_id: str | None = None
    simulated_data: bool = False


class PositionMark(StrictModel):
    position_id: str
    marked_at: datetime = Field(default_factory=timeutil.now_utc)
    ltp: float | None = None
    unrealized_pnl_inr: float | None = None
    mae_inr: float | None = None
    mfe_inr: float | None = None
    data_status: str | None = None


class ReconcileDiscrepancy(StrictModel):
    kind: str
    reference: str
    internal: Any = None
    external: Any = None
    severity: str = "warning"
    note: str | None = None


class ReconciliationReport(StrictModel):
    run_id: str = Field(default_factory=lambda: new_id("recon"))
    started_at: datetime = Field(default_factory=timeutil.now_utc)
    finished_at: datetime | None = None
    matched_orders: int = 0
    matched_fills: int = 0
    matched_positions: int = 0
    discrepancies: list[ReconcileDiscrepancy] = Field(default_factory=list)
    status: str = "OK"
    notes: list[str] = Field(default_factory=list)


class KillSwitchState(StrictModel):
    active: bool = False
    reason: str | None = None
    activated_by: str | None = None
    activated_at: datetime | None = None
    deactivated_at: datetime | None = None
    blocks_new_entries: bool = True


class ExecutionModeInfo(StrictModel):
    trading_mode: str
    live_trading_enabled: bool
    live_adapter_present: bool = False
    live_order_path_enabled: bool = False
    paper_only: bool = True
    reasons: list[str] = Field(default_factory=list)
