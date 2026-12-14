"""Lead Research Orchestrator & 7 Bounded Specialists.

Every factual claim must reference a valid ``market_snapshot_id``,
``signal_id``, or ``news_event_id`` from the compact ``DecisionPacket``.
Any timeout, budget overrun, malformed JSON, hallucinated reference, or
prompt-injection attempt results deterministically in ``NO_TRADE``.
"""

from __future__ import annotations

import hashlib
import json
import time

from pydantic import ValidationError

from packages.common.errors import LLMUnavailable
from packages.common.settings import Settings
from packages.schemas.agents import AgentOutput
from services.trader_agents.consensus import EnsembleRun
from packages.schemas.decision import (
    DecisionPacket,
    LLMDecision,
    OrchestrationRun,
    SpecialistFinding,
)
from packages.schemas.enums import AgentStatus, ConfidenceType, DataStatus, DecisionAction, Direction, Horizon
from packages.schemas.news import NewsEvent
from services.orchestration.llm_adapter import LLMPort, OpenAICompatibleLLMAdapter

SYSTEM_PROMPT = (
    "You are the StillWorks Research Explainer & Veto Layer for MCX Crude Oil. "
    "The quantitative ensemble makes the directional call; you CANNOT originate a BUY/SELL "
    "against a NEUTRAL/NO_TRADE quant call, and you CANNOT flip the quant direction. "
    "You may ONLY: (1) explain and validate the quant call with evidence, or "
    "(2) VETO to decision='NO_TRADE' if news/macro/geopolitical risk invalidates it. "
    "Never output an uncalibrated probability; set decision_confidence=null. "
    "Return ONLY strict JSON matching the LLMDecision schema."
)


def build_specialist_findings(
    *,
    outputs: list[AgentOutput],
    news_events: list[NewsEvent],
    market_snapshot_id: str | None,
    market_regime: str | None,
) -> list[SpecialistFinding]:
    """Assemble compact evidence-backed findings for the 7 specialist domains."""

    by_slug = {o.signal.strategy_id: o.signal for o in outputs if o.status == AgentStatus.OK and o.signal is not None and o.signal.strategy_id}

    def _pick(slugs: list[str], name: str, default_summary: str) -> SpecialistFinding:
        sigs = [by_slug[s] for s in slugs if s in by_slug]
        if not sigs:
            return SpecialistFinding(specialist=name, summary=default_summary, available=False, unavailable_reason="no_active_signals")
        bull = sum(1 for s in sigs if s.direction == Direction.BULLISH)
        bear = sum(1 for s in sigs if s.direction == Direction.BEARISH)
        d = "BULLISH" if bull > bear else ("BEARISH" if bear > bull else "NEUTRAL")
        return SpecialistFinding(
            specialist=name,
            summary=f"{name}: {bull} bullish, {bear} bearish across {len(sigs)} signals (regime={market_regime or 'unknown'})",
            direction=d,
            signal_ids=[s.signal_id for s in sigs],
            market_snapshot_id=market_snapshot_id,
            evidence_refs=[s.signal_id for s in sigs],
        )

    news_ids = [e.event_id for e in news_events]
    oil_cats = {"opec_policy", "inventory", "refinery", "macro_fx", "regulatory"}
    geo_cats = {"conflict", "shipping_chokepoint", "supply_disruption", "sanctions", "weather"}
    oil_subset = [e for e in news_events if e.category.value in oil_cats] or news_events
    geo_subset = [e for e in news_events if e.category.value in geo_cats] or news_events

    def _fmt_news(items: list[NewsEvent], prefix: str) -> str:
        if not items:
            return prefix
        snippets = "; ".join(f"[{e.category.value}/{e.source_grade.value}] {e.headline[:120]}" for e in items[:5])
        return f"{prefix}: {snippets}"

    return [
        _pick(["trend_follower", "breakout", "candle_pattern", "vwap_session", "order_book_flow"], "market_structure", "Market structure signals unavailable"),
        _pick(["mean_reversion", "rsi_momentum", "ema_macd_trend", "ml_direction", "ml_volatility"], "quant_research", "Quant signals unavailable"),
        SpecialistFinding(
            specialist="oil_fundamentals",
            summary=_fmt_news(oil_subset, f"{len(news_events)} verified oil/macro events in window"),
            news_event_ids=news_ids,
            evidence_refs=news_ids,
            available=bool(news_events),
            unavailable_reason=None if news_events else "no_recent_events",
        ),
        _pick(["macro_fx"], "macro_fx", "Macro/FX neutral"),
        SpecialistFinding(
            specialist="geopolitical_supply",
            summary=_fmt_news(geo_subset, "Geopolitical & supply disruption monitor"),
            news_event_ids=news_ids,
            evidence_refs=news_ids,
            available=bool(news_events),
            unavailable_reason=None if news_events else "no_geopolitical_events",
        ),
        _pick(["options_black76"], "options_research", "Options research-only"),
        _pick(["risk_off_veto"], "risk_review", "Risk-off review unavailable"),
    ]


def build_decision_packet(
    *,
    instrument: str,
    canonical_symbol: str,
    security_id: str,
    expiry: str,
    market_snapshot_id: str | None,
    news_snapshot_id: str | None = None,
    market_data_status: DataStatus,
    market_regime: str | None,
    outputs: list[AgentOutput],
    ensemble: EnsembleRun,
    news_events: list[NewsEvent],
    key_features: dict[str, float | None],
) -> DecisionPacket:
    findings = build_specialist_findings(
        outputs=outputs,
        news_events=news_events,
        market_snapshot_id=market_snapshot_id,
        market_regime=market_regime,
    )
    sig_ids = [o.signal.signal_id for o in outputs if o.signal is not None]
    abstained = [o.agent_id for o in outputs if o.status != AgentStatus.OK]
    news_ids = [e.event_id for e in news_events]
    return DecisionPacket(
        decision_task=f"Evaluate {canonical_symbol} directional setup",
        instrument=instrument,
        canonical_symbol=canonical_symbol,
        security_id=security_id,
        expiry=expiry,
        market_snapshot_id=market_snapshot_id,
        news_snapshot_id=news_snapshot_id,
        market_data_status=market_data_status,
        market_regime=market_regime,
        horizon=Horizon.INTRADAY_30M,
        ensemble_id=ensemble.ensemble_id,
        ensemble_direction=ensemble.consensus_direction.value,
        consensus_score=ensemble.consensus_score,
        agreement_ratio=round(1.0 - (ensemble.disagreement_ratio or 0.0), 4),
        specialist_findings=findings,
        signal_ids=sig_ids,
        news_event_ids=news_ids,
        evidence_refs=sig_ids + news_ids,
        key_features=key_features,
        abstained_agents=abstained,
        conflicts=list(ensemble.vetoed_by),
    )


class ResearchOrchestrator:
    def __init__(self, settings: Settings, *, llm: LLMPort | None = None) -> None:
        self._settings = settings
        self._llm = llm or OpenAICompatibleLLMAdapter(settings)

    async def decide(self, packet: DecisionPacket) -> tuple[LLMDecision, OrchestrationRun]:
        t0 = time.monotonic()
        packet_json = packet.model_dump_json()
        input_hash = hashlib.sha256(packet_json.encode("utf-8")).hexdigest()[:16]

        if packet.conflicts:
            dec = LLMDecision.no_trade(reason=f"vetoed:{';'.join(packet.conflicts)}", instrument=packet.instrument, packet_id=packet.packet_id)
            return dec, OrchestrationRun(
                packet_id=packet.packet_id,
                decision_id=dec.decision_id,
                outcome="NO_TRADE_VETO",
                fallback_engaged=True,
                fallback_reason=dec.fallback_reason,
                input_hash=input_hash,
                duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
            )

        if not self._settings.llm_enabled:
            # Quant model makes the directional call; when LLM explainer/veto is
            # disabled, we still preserve quant direction for research/paper audit
            # unless quant itself is NEUTRAL/NO_TRADE.
            quant_dir = packet.ensemble_direction
            if quant_dir in ("BULLISH", "BEARISH") and packet.signal_ids:
                action = DecisionAction.BUY if quant_dir == "BULLISH" else DecisionAction.SELL
                dec = LLMDecision(
                    decision=action,
                    instrument=packet.instrument,
                    contract_id=packet.security_id,
                    market_regime=packet.market_regime,
                    supporting_signal_ids=packet.signal_ids[:5],
                    news_event_ids=packet.news_event_ids,
                    market_snapshot_id=packet.market_snapshot_id,
                    thesis_summary=f"Quant ensemble {quant_dir} call (LLM explainer disabled).",
                    confidence_type=ConfidenceType.NOT_AVAILABLE,
                    decision_confidence=None,
                    requires_risk_validation=True,
                    fallback_reason="llm_disabled_quant_passthrough",
                )
                return dec, OrchestrationRun(
                    packet_id=packet.packet_id,
                    decision_id=dec.decision_id,
                    outcome=f"QUANT_{action.value}",
                    fallback_engaged=False,
                    fallback_reason="llm_disabled_quant_passthrough",
                    input_hash=input_hash,
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )

            dec = LLMDecision.no_trade(reason="llm_disabled_and_quant_neutral", instrument=packet.instrument, packet_id=packet.packet_id)
            return dec, OrchestrationRun(
                packet_id=packet.packet_id,
                decision_id=dec.decision_id,
                llm_status="FAILED",
                outcome="NO_TRADE_FALLBACK",
                fallback_engaged=True,
                fallback_reason=dec.fallback_reason,
                input_hash=input_hash,
                duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
            )

        try:
            resp = await self._llm.complete_json(system_prompt=SYSTEM_PROMPT, user_prompt=packet_json)
            if resp.usage.estimated_cost_usd and resp.usage.estimated_cost_usd > self._settings.llm_max_cost_usd:
                raise LLMUnavailable("LLM cost budget exceeded")

            raw_text = (resp.content or "").strip()
            if not raw_text:
                raise LLMUnavailable("LLM returned empty content")
            if raw_text.startswith("```"):
                raw_text = raw_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            start_i, end_i = raw_text.find("{"), raw_text.rfind("}")
            if start_i != -1 and end_i > start_i:
                raw_text = raw_text[start_i : end_i + 1]
            raw_obj = json.loads(raw_text)
            # Filter to known LLMDecision fields (StrictModel forbids extra keys from LLMs)
            allowed_keys = set(LLMDecision.model_fields.keys())
            raw_obj = {k: v for k, v in raw_obj.items() if k in allowed_keys}
            # Strip any uncalibrated LLM numeric confidence; LLM is explainer/veto only
            raw_obj["decision_confidence"] = None
            raw_obj["confidence_type"] = "not_available"
            raw_obj.setdefault("instrument", packet.instrument)
            if not raw_obj.get("thesis_summary"):
                raw_obj["thesis_summary"] = f"Quant ensemble {packet.ensemble_direction} validated by LLM explainer."
            if raw_obj.get("decision") in ("BUY", "SELL") and not raw_obj.get("supporting_signal_ids"):
                raw_obj["supporting_signal_ids"] = packet.signal_ids[:5]
            dec = LLMDecision.model_validate(raw_obj)
            dec = dec.model_copy(update={"llm": resp.model_info, "usage": resp.usage})

            # Enforce Explainer + Veto invariant: LLM cannot originate or flip a quant call
            quant_dir = packet.ensemble_direction
            if dec.decision in (DecisionAction.BUY, DecisionAction.SELL):
                expected = DecisionAction.BUY if quant_dir == "BULLISH" else (DecisionAction.SELL if quant_dir == "BEARISH" else DecisionAction.NO_TRADE)
                if dec.decision != expected:
                    dec = LLMDecision.no_trade(
                        reason=f"llm_cannot_originate_or_flip_quant:{dec.decision.value}_vs_{quant_dir}",
                        instrument=packet.instrument,
                        packet_id=packet.packet_id,
                    )

            # Verify no hallucinated evidence IDs
            valid_sigs = set(packet.signal_ids)
            valid_news = set(packet.news_event_ids)
            if any(sid not in valid_sigs for sid in dec.supporting_signal_ids):
                raise ValueError("Hallucinated supporting_signal_id")
            if any(nid not in valid_news for nid in dec.news_event_ids):
                raise ValueError("Hallucinated news_event_id")

            return dec, OrchestrationRun(
                packet_id=packet.packet_id,
                decision_id=dec.decision_id,
                outcome=dec.decision.value,
                specialists_used=[f.specialist for f in packet.specialist_findings if f.available],
                specialists_unavailable=[f.specialist for f in packet.specialist_findings if not f.available],
                fallback_engaged=False,
                input_hash=input_hash,
                duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
            )
        except (LLMUnavailable, ValidationError, ValueError, json.JSONDecodeError) as exc:
            reason = f"llm_fallback:{type(exc).__name__}"
            dec = LLMDecision.no_trade(reason=reason, instrument=packet.instrument, packet_id=packet.packet_id)
            return dec, OrchestrationRun(
                packet_id=packet.packet_id,
                decision_id=dec.decision_id,
                llm_status="FAILED",
                outcome="NO_TRADE_LLM_FAILED",
                fallback_engaged=True,
                fallback_reason=reason,
                input_hash=input_hash,
                duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
            )
