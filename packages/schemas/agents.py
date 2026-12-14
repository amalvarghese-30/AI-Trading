"""Trader persona definitions and outputs (prompt section 10).

Twenty lightweight deterministic Python personas -- not twenty LLM calls. Each
persona declares its features, horizons, regime applicability and failure modes
so behaviour is auditable and unit-testable.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from packages.common import timeutil
from packages.common.ids import new_id
from packages.schemas.common import StrictModel
from packages.schemas.enums import (
    AgentStatus,
    DataStatus,
    Direction,
    Horizon,
    SCHEMA_VERSION,
)
from packages.schemas.signals import EntryConditions, FeatureRef, Signal, StopLogic, TargetLogic


class PersonaSpec(StrictModel):
    agent_id: str
    slug: str
    name: str
    description: str
    timeframe: str
    horizon: Horizon
    required_features: list[str] = Field(default_factory=list)
    optional_features: list[str] = Field(default_factory=list)
    max_data_age_seconds: int = 60
    min_warmup_bars: int = 30
    regimes: list[str] = Field(default_factory=lambda: ["trending", "ranging", "volatile", "quiet"])
    known_failure_modes: list[str] = Field(default_factory=list)
    risk_aversion: float = Field(default=0.5, ge=0.0, le=1.0)
    can_veto: bool = False
    tool_permissions: list[str] = Field(default_factory=list)
    enabled: bool = True


class AgentRunContext(StrictModel):
    """Bounded, point-in-time context handed to a persona.

    Agents receive computed features and a snapshot reference -- never raw
    database access, never broker tools.
    """

    run_id: str = Field(default_factory=lambda: new_id("arun"))
    as_of: datetime
    instrument: str
    canonical_symbol: str
    security_id: str
    expiry: str
    lot_size: int
    contract_size_barrels: float
    tick_size: float
    market_snapshot_id: str | None = None
    market_data_status: DataStatus
    features: dict[str, float | None] = Field(default_factory=dict)
    feature_refs: list[FeatureRef] = Field(default_factory=list)
    market_regime: str | None = None
    news_event_ids: list[str] = Field(default_factory=list)
    analogue_ids: list[str] = Field(default_factory=list)

    def feature(self, name: str) -> float | None:
        return self.features.get(name)


class AgentOutput(StrictModel):
    schema_version: str = SCHEMA_VERSION
    run_id: str
    agent_id: str
    status: AgentStatus
    signal: Signal | None = None
    abstain_reason: str | None = None
    missing_features: list[str] = Field(default_factory=list)
    stale_data: bool = False
    duration_ms: float | None = None
    produced_at: datetime = Field(default_factory=timeutil.now_utc)


class AgentSummaryRow(StrictModel):
    agent_id: str
    slug: str
    name: str
    timeframe: str
    horizon: Horizon
    status: AgentStatus
    direction: Direction | None = None
    model_score: float | None = None
    confidence_type: str | None = None
    horizon_label: str | None = None
    stale_data: bool = False
    last_run_at: datetime | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    abstain_reason: str | None = None
    tier: str | None = None


class PersonaPerformance(StrictModel):
    agent_id: str
    horizon: Horizon
    regime: str | None = None
    sample_count: int = 0
    win_rate: float | None = None
    net_expectancy_tick: float | None = None
    profit_factor: float | None = None
    max_drawdown_ticks: float | None = None
    data_status: str = "UNAVAILABLE"
    period_start: datetime | None = None
    period_end: datetime | None = None
    notes: list[str] = Field(default_factory=list)


class AgentCorrelation(StrictModel):
    agent_a: str
    agent_b: str
    horizon: Horizon
    correlation: float | None = None
    sample_count: int = 0
    note: str | None = None


def build_agent_signal(
    *,
    agent: PersonaSpec,
    ctx: AgentRunContext,
    direction: Direction,
    model_score: float | None,
    entry: EntryConditions | None = None,
    stop: StopLogic | None = None,
    target: TargetLogic | None = None,
    uncertainties: list[str] | None = None,
    risk_tags: list[str] | None = None,
    news_event_ids: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> Signal:
    """Construct a schema-valid persona signal with mandatory evidence links."""

    from packages.schemas.signals import InstrumentRef

    ref = InstrumentRef(
        instrument=ctx.instrument,
        canonical_symbol=ctx.canonical_symbol,
        security_id=ctx.security_id,
        expiry=ctx.expiry,
        exchange_segment="MCX_COMM",
        lot_size=ctx.lot_size,
        contract_size_barrels=ctx.contract_size_barrels,
        tick_size=ctx.tick_size,
    )
    return Signal(
        source_type="trader_persona",
        source_name=agent.name,
        strategy_id=agent.slug,
        strategy_version="1.0.0",
        agent_id=agent.agent_id,
        instrument_ref=ref,
        event_time=ctx.as_of,
        data_status=ctx.market_data_status,
        market_snapshot_id=ctx.market_snapshot_id,
        provenance_is_authentic=ctx.market_data_status is DataStatus.LIVE,
        direction=direction,
        horizon=agent.horizon,
        model_score=model_score,
        entry=entry,
        stop=stop,
        target=target,
        features=ctx.feature_refs,
        news_event_ids=list(news_event_ids if news_event_ids is not None else ctx.news_event_ids),
        uncertainties=list(uncertainties or []),
        risk_tags=list(risk_tags or []) + [f"agent:{agent.slug}"],
        model_metadata=dict(metadata or {}),
    )
