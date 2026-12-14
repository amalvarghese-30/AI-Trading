"""Canonical signal contract (prompt section 6).

Every quantitative model and every trader persona emits this shape. Missing
values must be ``None``; nothing is zero-filled and no confidence is invented.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from packages.common import timeutil
from packages.common.ids import new_id
from packages.schemas.common import StrictModel
from packages.schemas.enums import (
    ConfidenceType,
    DataStatus,
    Direction,
    Horizon,
    SCHEMA_VERSION,
    SourceGrade,
)


class InstrumentRef(StrictModel):
    """Contract identity carried by every signal.

    ``expiry``/``security_id`` must come from live contract resolution; a signal
    whose contract has expired is rejected downstream.
    """

    instrument: str
    canonical_symbol: str
    security_id: str
    trading_symbol: str | None = None
    expiry: str
    exchange_segment: str = "MCX_COMM"
    lot_size: int
    contract_size_barrels: float
    tick_size: float

    @model_validator(mode="after")
    def _positive_contract_metadata(self) -> InstrumentRef:
        if self.lot_size <= 0:
            raise ValueError("lot_size must be positive")
        if self.contract_size_barrels <= 0:
            raise ValueError("contract_size_barrels must be positive")
        if self.tick_size <= 0:
            raise ValueError("tick_size must be positive")
        return self


class EntryConditions(StrictModel):
    """Declarative entry conditions -- not arbitrary order values."""

    description: str
    reference_price: float | None = None
    trigger: str | None = None
    max_chase_ticks: float | None = None


class StopLogic(StrictModel):
    description: str
    stop_price: float | None = None
    stop_ticks: float | None = None
    atr_multiple: float | None = None


class TargetLogic(StrictModel):
    description: str
    target_price: float | None = None
    target_ticks: float | None = None
    reward_risk_ratio: float | None = None


class FeatureRef(StrictModel):
    """Point-in-time feature reference. Values are optional (missing stays missing)."""

    name: str
    value: float | None = None
    as_of: datetime | None = None
    source: str | None = None
    warmup_ok: bool = True


class Signal(StrictModel):
    schema_version: str = SCHEMA_VERSION
    signal_id: str = Field(default_factory=lambda: new_id("sig"))
    source_type: str
    source_name: str
    strategy_id: str | None = None
    strategy_version: str | None = None
    agent_id: str | None = None

    instrument_ref: InstrumentRef

    event_time: datetime
    received_at: datetime = Field(default_factory=timeutil.now_utc)
    timezone: str = "Asia/Kolkata"
    data_status: DataStatus
    market_snapshot_id: str | None = None
    provenance_is_authentic: bool = False

    direction: Direction
    horizon: Horizon

    #: Raw deterministic score (e.g. -1..+1). Never presented as probability.
    model_score: float | None = None
    #: Only populated when the model has been calibrated on out-of-sample data.
    calibrated_probability: float | None = None
    confidence_type: ConfidenceType = ConfidenceType.NOT_AVAILABLE

    expected_return: float | None = None
    expected_return_unit: str | None = None
    expected_volatility: float | None = None
    expected_range_ticks: float | None = None
    invalidation_conditions: list[str] = Field(default_factory=list)

    entry: EntryConditions | None = None
    stop: StopLogic | None = None
    target: TargetLogic | None = None

    features: list[FeatureRef] = Field(default_factory=list)
    news_event_ids: list[str] = Field(default_factory=list)
    historical_analogue_ids: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)

    uncertainties: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    risk_tags: list[str] = Field(default_factory=list)

    model_metadata: dict[str, Any] = Field(default_factory=dict)
    source_grade: SourceGrade | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _calibration_honesty(self) -> Signal:
        if self.calibrated_probability is not None:
            if not 0.0 <= self.calibrated_probability <= 1.0:
                raise ValueError("calibrated_probability must be within [0, 1]")
            if self.confidence_type is not ConfidenceType.CALIBRATED:
                raise ValueError(
                    "calibrated_probability supplied without confidence_type=CALIBRATED"
                )
        if self.confidence_type is ConfidenceType.CALIBRATED and self.calibrated_probability is None:
            raise ValueError("confidence_type=CALIBRATED requires a calibrated_probability")
        if self.event_time.tzinfo is None:
            raise ValueError("event_time must be timezone-aware")
        return self

    @property
    def is_actionable_direction(self) -> bool:
        return self.direction in {Direction.BULLISH, Direction.BEARISH}

    def requires_warmup(self) -> bool:
        return any(not f.warmup_ok for f in self.features)


class EnsembleMember(StrictModel):
    signal_id: str
    agent_id: str
    direction: Direction
    weight: float
    contribution: float
    rank: int | None = None


class EnsembleResult(StrictModel):
    ensemble_id: str = Field(default_factory=lambda: new_id("ens"))
    instrument: str
    horizon: Horizon
    as_of: datetime

    aggregation: str
    net_score: float | None = None
    direction: Direction
    agreement_ratio: float | None = None
    dispersion: float | None = None
    effective_participants: float | None = None
    veto_triggered: bool = False
    veto_reasons: list[str] = Field(default_factory=list)

    members: list[EnsembleMember] = Field(default_factory=list)
    correlation_matrix: dict[str, dict[str, float]] | None = None
    abstained_agents: list[str] = Field(default_factory=list)
    data_status: DataStatus
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _veto_requires_direction(self) -> EnsembleResult:
        if self.veto_triggered and self.direction is not Direction.NO_TRADE:
            raise ValueError("a vetoed ensemble must emit NO_TRADE")
        return self
