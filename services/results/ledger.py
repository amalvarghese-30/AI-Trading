"""Immutable result ledger, performance attribution, and model governance."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime

import numpy as np
from pydantic import Field

from packages.common import timeutil
from packages.common.ids import new_id
from packages.schemas.common import StrictModel
from packages.schemas.enums import ModelStage, PromotionStatus
from packages.schemas.research import (
    MetricValue,
    MetricsBundle,
    ModelPromotion,
    TradeRecord,
)


class DailyReport(StrictModel):
    report_date: date
    paper_trades: int = 0
    paper_net_pnl_inr: float | None = 0.0
    metrics: MetricsBundle = Field(default_factory=MetricsBundle)
    notes: list[str] = Field(default_factory=list)


@dataclass
class ModelVersionEntry:
    model_id: str
    name: str
    version: str
    stage: ModelStage = ModelStage.CANDIDATE
    metrics_summary: dict[str, float] = field(default_factory=dict)
    created_at: datetime = field(default_factory=timeutil.now_utc)


class ResultLedger:
    """Append-only result ledger with strategy attribution and model governance."""

    def __init__(self, *, fees_configured: bool = False) -> None:
        self._fees_configured = fees_configured
        self._trades: list[TradeRecord] = []
        self._models: dict[str, ModelVersionEntry] = {}
        self._promotions: list[ModelPromotion] = []

    def record_trade(self, trade: TradeRecord) -> None:
        self._trades.append(trade)

    @property
    def trades(self) -> list[TradeRecord]:
        return list(self._trades)

    def compute_metrics(self) -> MetricsBundle:
        n = len(self._trades)
        if n == 0:
            return MetricsBundle(
                trade_count=0,
                cost_model_configured=self._fees_configured,
                unavailable_metrics=["sharpe_ratio", "sortino_ratio", "profit_factor", "win_rate"],
            )

        pnls = np.array([t.net_pnl_inr or 0.0 for t in self._trades], dtype=float)
        wins = pnls[pnls > 0]
        losses = pnls[pnls < 0]
        net_total = float(np.sum(pnls))
        win_rate = float(len(wins) / n)
        gross_win = float(np.sum(wins))
        gross_loss = abs(float(np.sum(losses)))
        profit_factor = (gross_win / gross_loss) if gross_loss > 0 else None

        eq = np.cumsum(pnls)
        peaks = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
        max_dd = float(np.max(peaks - eq)) if len(eq) else 0.0

        std = float(np.std(pnls, ddof=1)) if n > 1 else 0.0
        sharpe = (float(np.mean(pnls)) / std * math.sqrt(n)) if std > 0 else None

        p_start = self._trades[0].entry_time
        p_end = self._trades[-1].exit_time or self._trades[-1].entry_time
        status = "SIMULATED" if any(t.simulated_data for t in self._trades) else "PAPER"

        metrics = [
            MetricValue(name="net_pnl_inr", value=round(net_total, 2), unit="INR", sample_size=n, period_start=p_start, period_end=p_end, costs_included=self._fees_configured, data_quality_status=status),
            MetricValue(name="win_rate", value=round(win_rate, 4), unit="ratio", sample_size=n, period_start=p_start, period_end=p_end, costs_included=self._fees_configured, data_quality_status=status),
            MetricValue(name="max_drawdown_inr", value=round(max_dd, 2), unit="INR", sample_size=n, period_start=p_start, period_end=p_end, costs_included=self._fees_configured, data_quality_status=status),
        ]
        if profit_factor is not None:
            metrics.append(MetricValue(name="profit_factor", value=round(profit_factor, 4), unit="ratio", sample_size=n, period_start=p_start, period_end=p_end, costs_included=self._fees_configured, data_quality_status=status))
        if sharpe is not None:
            metrics.append(MetricValue(name="sharpe_sample", value=round(sharpe, 4), unit="ratio", sample_size=n, period_start=p_start, period_end=p_end, costs_included=self._fees_configured, data_quality_status=status))

        return MetricsBundle(
            trade_count=n,
            metrics=metrics,
            cost_model_configured=self._fees_configured,
            is_simulation=any(t.simulated_data for t in self._trades),
        )

    def attribute_by_strategy(self) -> dict[str, dict[str, float | int]]:
        buckets: dict[str, list[float]] = {}
        for t in self._trades:
            key = t.strategy_id or "unattributed"
            buckets.setdefault(key, []).append(t.net_pnl_inr or 0.0)
        return {
            k: {
                "trades": len(v),
                "net_pnl_inr": round(sum(v), 2),
                "win_rate": round(sum(1 for x in v if x > 0) / len(v), 4),
            }
            for k, v in buckets.items()
        }

    # Champion / Challenger Model Governance (never auto-promotes)
    def register_model(self, name: str, version: str, metrics_summary: dict[str, float] | None = None) -> ModelVersionEntry:
        mid = new_id("mdl")
        entry = ModelVersionEntry(model_id=mid, name=name, version=version, stage=ModelStage.CHALLENGER, metrics_summary=metrics_summary or {})
        self._models[mid] = entry
        return entry

    def promote_model(self, model_id: str, *, approved_by: str, reason: str) -> ModelPromotion:
        if not approved_by.strip():
            raise ValueError("Human approver is required; automated promotion is forbidden")
        target = self._models[model_id]
        for m in self._models.values():
            if m.stage == ModelStage.CHAMPION and m.model_id != model_id:
                m.stage = ModelStage.RETIRED
        prev = target.stage
        target.stage = ModelStage.CHAMPION
        rec = ModelPromotion(
            model_id=model_id,
            from_stage=prev,
            to_stage=ModelStage.CHAMPION,
            status=PromotionStatus.APPROVED,
            approved_by=approved_by,
            decided_at=timeutil.now_utc(),
            evidence={"reason": reason},
        )
        self._promotions.append(rec)
        return rec

    def rollback_model(self, model_id: str, *, approved_by: str, reason: str) -> ModelPromotion:
        target = self._models[model_id]
        prev = target.stage
        target.stage = ModelStage.RETIRED
        rec = ModelPromotion(
            model_id=model_id,
            from_stage=prev,
            to_stage=ModelStage.RETIRED,
            status=PromotionStatus.ROLLED_BACK,
            approved_by=approved_by,
            decided_at=timeutil.now_utc(),
            evidence={"reason": reason},
        )
        self._promotions.append(rec)
        return rec

    def generate_daily_report(self) -> DailyReport:
        today = timeutil.to_ist(timeutil.now_utc()).date()
        bundle = self.compute_metrics()
        net_m = bundle.get("net_pnl_inr")
        return DailyReport(
            report_date=today,
            paper_trades=len(self._trades),
            paper_net_pnl_inr=net_m.value if net_m else 0.0,
            metrics=bundle,
            notes=["Paper trading report; costs_configured=" + str(self._fees_configured)],
        )
