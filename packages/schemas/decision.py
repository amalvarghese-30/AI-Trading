"""LLM decision-support contracts (prompt sections 11 and 12).

The LLM emits a *proposal*, never an order. Deterministic services compute the
actual order parameters. Every claim must reference evidence; a missing or
invalid reference forces ``NO_TRADE``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field, field_validator, model_validator

from packages.common import timeutil
from packages.common.ids import new_id
from packages.schemas.common import StrictModel
from packages.schemas.enums import ConfidenceType, DataStatus, DecisionAction, Horizon, SCHEMA_VERSION


class LLMModelInfo(StrictModel):
    provider: str
    model: str
    model_version: str | None = None
    base_url: str | None = None
    temperature: float | None = None
    prompt_template_version: str
    prompt_hash: str | None = None
    is_local: bool = False


class LLMUsage(StrictModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: float | None = None
    latency_ms: float | None = None
    attempts: int = 1
    http_status: int | None = None


class SpecialistFinding(StrictModel):
    """Evidence-backed structured finding from one bounded specialist."""

    specialist: str
    summary: str
    direction: str | None = None
    confidence: float | None = None
    confidence_type: ConfidenceType = ConfidenceType.UNCALIBRATED
    evidence_refs: list[str] = Field(default_factory=list)
    signal_ids: list[str] = Field(default_factory=list)
    news_event_ids: list[str] = Field(default_factory=list)
    market_snapshot_id: str | None = None
    disagreements: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    available: bool = True
    unavailable_reason: str | None = None


class DecisionPacket(StrictModel):
    """Compact, self-contained input to the LLM. Never a database dump."""

    packet_id: str = Field(default_factory=lambda: new_id("dpkt"))
    decision_task: str
    instrument: str
    canonical_symbol: str
    security_id: str
    expiry: str
    created_at: datetime = Field(default_factory=timeutil.now_utc)
    market_snapshot_id: str | None = None
    news_snapshot_id: str | None = None
    market_data_status: DataStatus
    market_regime: str | None = None
    horizon: Horizon

    ensemble_id: str | None = None
    ensemble_direction: str | None = None
    consensus_score: float | None = None
    agreement_ratio: float | None = None

    specialist_findings: list[SpecialistFinding] = Field(default_factory=list)
    signal_ids: list[str] = Field(default_factory=list)
    news_event_ids: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)

    key_features: dict[str, float | None] = Field(default_factory=dict)
    risk_context: dict[str, Any] = Field(default_factory=dict)
    uncertainties: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    abstained_agents: list[str] = Field(default_factory=list)

    prompt_template_version: str = "decision-v1"
    token_estimate: int | None = None
    redaction_applied: bool = True


class LLMDecision(StrictModel):
    """Strictly validated decision output.

    ``decision_confidence`` must be ``None`` unless the model has been
    calibrated; we never present an uncalibrated number as a probability.
    """

    schema_version: str = SCHEMA_VERSION
    decision_id: str = Field(default_factory=lambda: new_id("dec"))
    decision: DecisionAction
    instrument: str
    contract_id: str | None = None
    horizon_minutes: int | None = Field(default=None, ge=1, le=10_080)
    decision_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_type: ConfidenceType = ConfidenceType.NOT_AVAILABLE
    market_regime: str | None = None
    supporting_signal_ids: list[str] = Field(default_factory=list)
    contradicting_signal_ids: list[str] = Field(default_factory=list)
    news_event_ids: list[str] = Field(default_factory=list)
    market_snapshot_id: str | None = None
    thesis_summary: str
    invalidation_conditions: list[str] = Field(default_factory=list)
    proposed_entry_condition: str | None = None
    proposed_stop_condition: str | None = None
    proposed_target_logic: str | None = None
    uncertainties: list[str] = Field(default_factory=list)
    requires_risk_validation: bool = True
    evidence_refs: list[str] = Field(default_factory=list)
    fallback_reason: str | None = None
    llm: LLMModelInfo | None = None
    usage: LLMUsage | None = None
    created_at: datetime = Field(default_factory=timeutil.now_utc)

    @field_validator("thesis_summary")
    @classmethod
    def _thesis_not_empty(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("thesis_summary must not be empty")
        return value.strip()

    @model_validator(mode="after")
    def _confidence_honesty(self) -> LLMDecision:
        if self.decision_confidence is not None and self.confidence_type is not ConfidenceType.CALIBRATED:
            raise ValueError(
                "decision_confidence requires confidence_type=calibrated; "
                "uncalibrated scores must be reported as null"
            )
        if self.decision in {DecisionAction.BUY, DecisionAction.SELL}:
            if not self.supporting_signal_ids and not self.news_event_ids and not self.evidence_refs:
                raise ValueError("actionable decisions require at least one evidence reference")
        return self

    @classmethod
    def no_trade(cls, *, reason: str, instrument: str, packet_id: str | None = None) -> LLMDecision:
        return cls(
            decision=DecisionAction.NO_TRADE,
            instrument=instrument,
            thesis_summary="No trade: deterministic fallback engaged.",
            fallback_reason=reason,
            confidence_type=ConfidenceType.NOT_AVAILABLE,
            requires_risk_validation=True,
        )


class OrchestrationRun(StrictModel):
    run_id: str = Field(default_factory=lambda: new_id("orch"))
    llm_request_id: str = Field(default_factory=lambda: new_id("llm"))
    llm_status: str = "COMPLETED"
    packet_id: str
    decision_id: str | None = None
    outcome: str
    specialists_used: list[str] = Field(default_factory=list)
    specialists_unavailable: list[str] = Field(default_factory=list)
    fallback_engaged: bool = False
    fallback_reason: str | None = None
    prompt_template_version: str = "decision-v1"
    input_hash: str | None = None
    duration_ms: float | None = None
    created_at: datetime = Field(default_factory=timeutil.now_utc)
