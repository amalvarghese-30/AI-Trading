"""Database persistence repository for full scan, decision, risk, and order lineage."""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import desc, select

from packages.common import timeutil
from packages.db.base import Database
from packages.db.models import (
    DecisionPacketRow,
    JobRun,
    LLMDecisionRow,
    OrderRow,
    RiskDecisionRow,
)
from packages.schemas.decision import DecisionPacket, LLMDecision
from packages.schemas.execution import OrderRecord
from packages.schemas.risk import RiskDecision

log = logging.getLogger(__name__)


class AuditRepository:
    """Persists and restores scan, decision, risk, and paper-order lineage."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def save_scan(self, scan_meta: dict, *, started_at: datetime, finished_at: datetime) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    JobRun(
                        id=scan_meta["run_id"],
                        job_name="research_scan",
                        started_at=started_at,
                        finished_at=finished_at,
                        status=scan_meta.get("execution_status", "COMPLETED"),
                        detail=scan_meta,
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist scan %s: %s", scan_meta.get("run_id"), exc)

    def save_packet(self, packet: DecisionPacket) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    DecisionPacketRow(
                        packet_id=packet.packet_id,
                        decision_task=packet.decision_task,
                        instrument=packet.instrument,
                        canonical_symbol=packet.canonical_symbol,
                        security_id=packet.security_id,
                        expiry=packet.expiry,
                        market_snapshot_id=packet.market_snapshot_id,
                        market_data_status=packet.market_data_status.value,
                        market_regime=packet.market_regime,
                        horizon=packet.horizon.value,
                        ensemble_id=packet.ensemble_id,
                        prompt_template_version=packet.prompt_template_version,
                        token_estimate=packet.token_estimate,
                        payload=packet.model_dump(mode="json"),
                        created_at=packet.created_at,
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist packet %s: %s", packet.packet_id, exc)

    def save_decision(self, dec: LLMDecision, *, packet_id: str | None = None) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    LLMDecisionRow(
                        decision_id=dec.decision_id,
                        packet_id=packet_id,
                        decision=dec.decision.value,
                        instrument=dec.instrument,
                        contract_id=dec.contract_id,
                        horizon_minutes=dec.horizon_minutes,
                        decision_confidence=dec.decision_confidence,
                        confidence_type=dec.confidence_type.value,
                        market_regime=dec.market_regime,
                        thesis_summary=dec.thesis_summary,
                        market_snapshot_id=dec.market_snapshot_id,
                        supporting_signal_ids=dec.supporting_signal_ids,
                        contradicting_signal_ids=dec.contradicting_signal_ids,
                        news_event_ids=dec.news_event_ids,
                        invalidation_conditions=dec.invalidation_conditions,
                        uncertainties=dec.uncertainties,
                        proposed_entry_condition=dec.proposed_entry_condition,
                        proposed_stop_condition=dec.proposed_stop_condition,
                        proposed_target_logic=dec.proposed_target_logic,
                        requires_risk_validation=dec.requires_risk_validation,
                        fallback_reason=dec.fallback_reason,
                        provider=dec.llm.provider if dec.llm else None,
                        model=dec.llm.model if dec.llm else None,
                        prompt_template_version=dec.llm.prompt_template_version if dec.llm else None,
                        prompt_hash=dec.llm.prompt_hash if dec.llm else None,
                        usage=dec.usage.model_dump(mode="json") if dec.usage else None,
                        payload=dec.model_dump(mode="json"),
                        created_at=dec.created_at,
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist decision %s: %s", dec.decision_id, exc)

    def save_risk_decision(self, risk_dec: RiskDecision) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    RiskDecisionRow(
                        risk_decision_id=risk_dec.risk_decision_id,
                        verdict=risk_dec.verdict.value,
                        instrument=risk_dec.instrument,
                        side=risk_dec.side.value if risk_dec.side else None,
                        strategy_id=risk_dec.strategy_id,
                        decision_id=risk_dec.decision_id,
                        reason=risk_dec.reason,
                        lots=risk_dec.sizing.lots,
                        sizing=risk_dec.sizing.model_dump(mode="json"),
                        context=risk_dec.context.model_dump(mode="json") if risk_dec.context else None,
                        failed_rules=risk_dec.failed_rules,
                        review_rules=risk_dec.review_rules,
                        policy_version=risk_dec.policy_version,
                        engine_version=risk_dec.engine_version,
                        config_fingerprint=risk_dec.config_fingerprint,
                        authentic_market_data=risk_dec.authentic_market_data,
                        is_simulation=risk_dec.is_simulation,
                        evaluated_at=risk_dec.evaluated_at,
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist risk decision %s: %s", risk_dec.risk_decision_id, exc)

    def save_order(self, order: OrderRecord) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    OrderRow(
                        client_order_id=order.client_order_id,
                        exchange_order_id=order.exchange_order_id,
                        idempotency_key=getattr(order, "idempotency_key", None),
                        instrument=order.instrument,
                        canonical_symbol=order.canonical_symbol,
                        security_id=order.security_id,
                        expiry=getattr(order, "expiry", None) or "",
                        side=order.side.value,
                        order_type=order.order_type.value,
                        lots=order.lots,
                        limit_price=order.limit_price,
                        reference_price=order.reference_price,
                        stop_price=getattr(order, "stop_price", None),
                        target_price=getattr(order, "target_price", None),
                        status=order.status.value,
                        origin=order.origin.value,
                        trade_proposal_id=getattr(order, "trade_proposal_id", None),
                        risk_decision_id=getattr(order, "risk_decision_id", None),
                        filled_lots=order.filled_lots,
                        average_fill_price=order.average_fill_price,
                        fees_inr=getattr(order, "fees_inr", 0.0) or 0.0,
                        reject_reason=order.reject_reason,
                        simulated_data=getattr(order, "simulated_data", False),
                        created_at=getattr(order, "created_at", None) or getattr(order, "placed_at", None) or timeutil.now_utc(),
                        submitted_at=getattr(order, "submitted_at", None),
                        acknowledged_at=getattr(order, "acknowledged_at", None),
                        completed_at=getattr(order, "completed_at", None),
                        payload=order.model_dump(mode="json"),
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist order %s: %s", order.client_order_id, exc)

    def load_latest_state(self) -> dict:
        out: dict = {"scan": None, "packet": None, "decision": None, "orders": []}
        try:
            with self._db.session() as s:
                job = s.execute(select(JobRun).where(JobRun.job_name == "research_scan").order_by(desc(JobRun.started_at)).limit(1)).scalar_one_or_none()
                if job and job.detail:
                    out["scan"] = job.detail
                pkt = s.execute(select(DecisionPacketRow).order_by(desc(DecisionPacketRow.created_at)).limit(1)).scalar_one_or_none()
                if pkt and pkt.payload:
                    out["packet"] = DecisionPacket.model_validate(pkt.payload)
                dec = s.execute(select(LLMDecisionRow).order_by(desc(LLMDecisionRow.created_at)).limit(1)).scalar_one_or_none()
                if dec and dec.payload:
                    out["decision"] = LLMDecision.model_validate(dec.payload)
                ord_rows = s.execute(select(OrderRow).order_by(desc(OrderRow.created_at)).limit(50)).scalars().all()
                out["orders"] = [OrderRecord.model_validate(r.payload) for r in ord_rows if r.payload]
        except Exception as exc:
            log.warning("Failed to load persisted state: %s", exc)
        return out
