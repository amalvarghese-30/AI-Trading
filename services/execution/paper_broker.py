"""Paper Broker & Execution Adapter (live trading hard-disabled by default)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Protocol

from packages.common import timeutil
from packages.common.errors import ExecutionDisabled, KillSwitchActive, NotFound, ValidationFailure
from packages.common.ids import new_id
from packages.common.settings import Settings
from packages.schemas.enums import OrderOrigin, OrderSide, OrderStatus
from packages.schemas.execution import (
    BrokerFunds,
    BrokerProfile,
    FillRecord,
    OrderRecord,
    OrderRequest,
    PositionRecord,
    ReconciliationReport,
)


class BrokerPort(Protocol):
    async def get_profile(self) -> BrokerProfile: ...
    async def get_funds(self) -> BrokerFunds: ...
    async def get_positions(self) -> list[PositionRecord]: ...
    async def get_orders(self) -> list[OrderRecord]: ...
    async def get_trades(self) -> list[FillRecord]: ...
    async def place_order(self, req: OrderRequest, *, approval_hash: str | None = None, market_bid: float | None = None, market_ask: float | None = None, contract_multiplier: float = 100.0) -> OrderRecord: ...
    async def modify_order(self, order_id: str, *, limit_price: float | None = None, lots: int | None = None) -> OrderRecord: ...
    async def cancel_order(self, order_id: str) -> OrderRecord: ...


@dataclass
class _PaperPositionState:
    instrument: str
    canonical_symbol: str
    security_id: str
    expiry: str
    net_lots: int = 0
    avg_entry_price: float = 0.0
    realized_pnl_inr: float = 0.0
    contract_multiplier: float = 100.0


class PaperBroker(BrokerPort):
    """In-memory / ledger-backed deterministic paper broker."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._cash_inr = settings.paper_starting_cash_inr
        self._margin_used_inr = 0.0
        self._orders: dict[str, OrderRecord] = {}
        self._by_idempotency: dict[str, str] = {}
        self._fills: list[FillRecord] = []
        self._positions: dict[str, _PaperPositionState] = {}

    def _assert_paper_safe(self, req: OrderRequest) -> None:
        if req.origin != OrderOrigin.PAPER:
            raise ExecutionDisabled("Live broker execution is hard-disabled by default")
        if self._settings.kill_switch_enabled:
            raise KillSwitchActive("Global kill switch is active; new entries are blocked")
        if req.order_type.value not in self._settings.execution_order_type_allowlist:
            raise ValidationFailure(f"Order type {req.order_type.value} is not in allowlist")

    async def get_profile(self) -> BrokerProfile:
        return BrokerProfile(
            broker="stillworks-paper-broker",
            account_ref="PAPER-DEFAULT",
            origin=OrderOrigin.PAPER,
            available_cash_inr=round(self._cash_inr, 2),
            margin_used_inr=round(self._margin_used_inr, 2),
            is_live=False,
        )

    async def get_funds(self) -> BrokerFunds:
        return BrokerFunds(
            available_cash_inr=round(self._cash_inr, 2),
            margin_used_inr=round(self._margin_used_inr, 2),
            source="paper",
            is_live=False,
        )

    async def get_positions(self) -> list[PositionRecord]:
        return [
            PositionRecord(
                instrument=p.instrument,
                canonical_symbol=p.canonical_symbol,
                security_id=p.security_id,
                expiry=p.expiry,
                side=OrderSide.BUY if p.net_lots > 0 else OrderSide.SELL,
                lots=abs(p.net_lots),
                entry_average_price=round(p.avg_entry_price, 2),
                simulated_data=True,
            )
            for p in self._positions.values()
            if p.net_lots != 0
        ]

    async def get_orders(self) -> list[OrderRecord]:
        return list(self._orders.values())

    async def get_trades(self) -> list[FillRecord]:
        return list(self._fills)

    async def place_order(
        self,
        req: OrderRequest,
        *,
        approval_hash: str | None = None,
        market_bid: float | None = None,
        market_ask: float | None = None,
        contract_multiplier: float = 100.0,
        slippage_ticks: float = 1.0,
        tick_size_inr: float = 1.0,
    ) -> OrderRecord:
        self._assert_paper_safe(req)
        if approval_hash is not None and approval_hash != req.ticket_hash():
            raise ValidationFailure("Approval hash mismatch: ticket parameters changed after approval")

        if req.idempotency_key and req.idempotency_key in self._by_idempotency:
            return self._orders[self._by_idempotency[req.idempotency_key]]

        if self._settings.paper_latency_ms > 0:
            await asyncio.sleep(min(self._settings.paper_latency_ms / 1000.0, 0.02))

        ref = req.limit_price or req.reference_price
        if req.side == OrderSide.BUY:
            base_px = market_ask if market_ask is not None else ref
            fill_px = (base_px + slippage_ticks * tick_size_inr) if base_px is not None else None
        else:
            base_px = market_bid if market_bid is not None else ref
            fill_px = (base_px - slippage_ticks * tick_size_inr) if base_px is not None else None

        if fill_px is None or fill_px <= 0:
            rec = OrderRecord(
                client_order_id=req.client_order_id,
                exchange_order_id=new_id("pord"),
                instrument=req.instrument,
                canonical_symbol=req.canonical_symbol,
                security_id=req.security_id,
                expiry=req.expiry,
                asset_class=req.asset_class,
                option_type=req.option_type,
                strike_inr=req.strike_inr,
                trading_symbol=req.trading_symbol,
                position_effect=req.position_effect,
                units_per_lot=req.units_per_lot or int(contract_multiplier),
                tick_size_inr=req.tick_size_inr or tick_size_inr,
                exit_trigger=req.exit_trigger,
                side=req.side,
                order_type=req.order_type,
                lots=req.lots,
                ordered_lots=req.lots,
                limit_price=req.limit_price,
                reference_price=req.reference_price,
                status=OrderStatus.REJECTED,
                reject_reason="No executable bid/ask or reference price available",
                origin=OrderOrigin.PAPER,
            )
            self._orders[req.client_order_id] = rec
            return rec

        ex_order_id = new_id("pord")
        if self._settings.paper_partial_fill_enabled and req.lots >= 2:
            first_lots = req.lots // 2
            rem_lots = req.lots - first_lots
            fill_slices = [first_lots, rem_lots]
        else:
            fill_slices = [req.lots]

        total_filled = 0
        total_fees = 0.0
        for idx, slice_lots in enumerate(fill_slices):
            fee = self._compute_fee(fill_px, slice_lots, contract_multiplier)
            total_fees += fee
            fill = FillRecord(
                client_order_id=req.client_order_id,
                exchange_order_id=ex_order_id,
                instrument=req.instrument,
                security_id=req.security_id,
                canonical_symbol=req.canonical_symbol,
                trading_symbol=req.trading_symbol,
                option_type=req.option_type,
                strike_inr=req.strike_inr,
                position_effect=req.position_effect,
                side=req.side,
                lots=slice_lots,
                price=round(fill_px, 2),
                fees_inr=round(fee, 2),
                slippage_ticks=slippage_ticks,
                is_partial=(len(fill_slices) > 1 and idx == 0),
            )
            self._fills.append(fill)
            self._apply_fill_to_position(req, slice_lots, fill_px, fee, contract_multiplier)
            total_filled += slice_lots

        now = timeutil.now_utc()
        rec = OrderRecord(
            client_order_id=req.client_order_id,
            exchange_order_id=ex_order_id,
            instrument=req.instrument,
            canonical_symbol=req.canonical_symbol,
            security_id=req.security_id,
            expiry=req.expiry,
            asset_class=req.asset_class,
            option_type=req.option_type,
            strike_inr=req.strike_inr,
            trading_symbol=req.trading_symbol,
            position_effect=req.position_effect,
            units_per_lot=req.units_per_lot or int(contract_multiplier),
            tick_size_inr=req.tick_size_inr or tick_size_inr,
            fees_inr=round(total_fees, 2),
            exit_trigger=req.exit_trigger,
            side=req.side,
            order_type=req.order_type,
            lots=req.lots,
            ordered_lots=req.lots,
            filled_lots=total_filled,
            limit_price=req.limit_price,
            reference_price=req.reference_price,
            stop_price=req.stop_price,
            target_price=req.target_price,
            average_fill_price=round(fill_px, 2),
            status=OrderStatus.FILLED if total_filled == req.lots else OrderStatus.PARTIALLY_FILLED,
            idempotency_key=req.idempotency_key,
            risk_decision_id=req.risk_decision_id,
            submitted_at=now,
            acknowledged_at=now,
            completed_at=now,
            origin=OrderOrigin.PAPER,
        )
        self._orders[req.client_order_id] = rec
        if req.idempotency_key:
            self._by_idempotency[req.idempotency_key] = req.client_order_id
        return rec

    def _compute_fee(self, price: float, lots: int, multiplier: float) -> float:
        from services.research.backtester import default_mcx_cost_model

        notional = price * lots * multiplier
        if self._settings.fees_configured:
            bps = sum(
                v or 0.0
                for v in (
                    self._settings.fee_brokerage_bps,
                    self._settings.fee_exchange_bps,
                    self._settings.fee_gst_bps,
                    self._settings.fee_stt_bps,
                    self._settings.fee_stamp_duty_bps,
                    self._settings.fee_sebi_turnover_bps,
                )
            )
            fixed = self._settings.fee_brokerage_per_order_inr or 0.0
            return fixed + notional * (bps / 10_000.0)
        cm = default_mcx_cost_model()
        bps = sum(
            v or 0.0
            for v in (cm.brokerage_bps, cm.exchange_bps, cm.gst_bps, cm.stt_bps, cm.stamp_duty_bps, cm.sebi_turnover_bps)
        )
        return (cm.brokerage_per_order_inr or 0.0) + notional * (bps / 10_000.0)

    def _apply_fill_to_position(self, req: OrderRequest, lots: int, price: float, fee: float, multiplier: float) -> None:
        pos = self._positions.setdefault(
            req.canonical_symbol,
            _PaperPositionState(
                instrument=req.instrument,
                canonical_symbol=req.canonical_symbol,
                security_id=req.security_id,
                expiry=req.expiry,
                contract_multiplier=multiplier,
            ),
        )
        signed = lots if req.side == OrderSide.BUY else -lots
        if pos.net_lots == 0 or (pos.net_lots > 0 and signed > 0) or (pos.net_lots < 0 and signed < 0):
            total_abs = abs(pos.net_lots) + abs(signed)
            pos.avg_entry_price = ((abs(pos.net_lots) * pos.avg_entry_price) + (abs(signed) * price)) / total_abs
            pos.net_lots += signed
        else:
            closing = min(abs(pos.net_lots), abs(signed))
            pnl = (price - pos.avg_entry_price) * closing * multiplier if pos.net_lots > 0 else (pos.avg_entry_price - price) * closing * multiplier
            pos.realized_pnl_inr += pnl - fee
            self._cash_inr += pnl - fee
            pos.net_lots += signed
            if pos.net_lots == 0:
                pos.avg_entry_price = 0.0
        self._cash_inr -= fee if pos.net_lots != 0 else 0.0

    async def modify_order(self, order_id: str, *, limit_price: float | None = None, lots: int | None = None) -> OrderRecord:
        rec = self._orders.get(order_id)
        if not rec:
            raise NotFound(f"Order {order_id} not found")
        if rec.status in (OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED):
            raise ValidationFailure(f"Cannot modify order in status {rec.status}")
        updated = rec.model_copy(update={"limit_price": limit_price or rec.limit_price, "lots": lots or rec.lots})
        self._orders[order_id] = updated
        return updated

    async def cancel_order(self, order_id: str) -> OrderRecord:
        rec = self._orders.get(order_id)
        if not rec:
            raise NotFound(f"Order {order_id} not found")
        if rec.status == OrderStatus.FILLED:
            raise ValidationFailure("Cannot cancel an already filled order")
        updated = rec.model_copy(update={"status": OrderStatus.CANCELLED})
        self._orders[order_id] = updated
        return updated

    async def reconcile(self) -> ReconciliationReport:
        return ReconciliationReport(
            matched_orders=len(self._orders),
            matched_fills=len(self._fills),
            matched_positions=len([p for p in self._positions.values() if p.net_lots != 0]),
            status="OK",
        )
