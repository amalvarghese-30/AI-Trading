from __future__ import annotations

from datetime import datetime, timezone
import httpx
import pytest

from packages.common.errors import ExecutionDisabled, KillSwitchActive, ValidationFailure
from packages.common.settings import Settings
from packages.schemas.agents import AgentRunContext
from packages.schemas.enums import AgentStatus, DataStatus, DecisionAction, OrderOrigin, OrderSide, OrderType, RiskVerdict
from packages.schemas.execution import OrderRequest
from packages.schemas.market import Contract
from packages.schemas.common import Provenance
from packages.schemas.enums import DataMode
from packages.schemas.risk import RiskContext
from services.execution.paper_broker import PaperBroker
from services.news_intelligence.pipeline import NewsArchive
from services.orchestration.llm_adapter import OpenAICompatibleLLMAdapter
from services.orchestration.orchestrator import ResearchOrchestrator, build_decision_packet
from services.results.ledger import ResultLedger
from services.risk_engine.engine import RiskEngine
from services.trader_agents.consensus import AgentRunManager


def _sample_contract() -> Contract:
    return Contract(
        security_id="576264",
        underlying_symbol="CRUDEOIL",
        trading_symbol="CRUDEOIL18DEC26FUT",
        canonical_symbol="CRUDEOIL@2026-12-18",
        expiry_date=datetime(2026, 12, 18, tzinfo=timezone.utc).date(),
        expiry_month="2026-12",
        contract_size_barrels=100,
        tick_size_paise=100,
        tick_size_inr=1.0,
        provenance=Provenance(data_mode=DataMode.RECORDED_FIXTURE, provider="test"),
    )


def test_twenty_personas_and_abstention():
    mgr = AgentRunManager()
    assert len(mgr.specs) == 20
    ctx = AgentRunContext(
        as_of=datetime(2026, 12, 10, 10, 30, tzinfo=timezone.utc),
        instrument="CRUDEOIL",
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        expiry="2026-12-18",
        lot_size=1,
        contract_size_barrels=100,
        tick_size=1.0,
        market_data_status=DataStatus.STALE,
        features={},  # empty -> required features missing
    )
    outputs, ensemble = mgr.run_all(ctx)
    assert len(outputs) == 20
    assert any(o.status == AgentStatus.ABSTAINED for o in outputs)
    assert ensemble.consensus_direction.value == "NO_TRADE"
    assert len(ensemble.vetoed_by) >= 1  # risk_off_veto fires on STALE


async def test_llm_orchestrator_fallbacks(test_settings: Settings):
    mgr = AgentRunManager()
    ctx = AgentRunContext(
        as_of=datetime(2026, 12, 10, 10, 30, tzinfo=timezone.utc),
        instrument="CRUDEOIL",
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        expiry="2026-12-18",
        lot_size=1,
        contract_size_barrels=100,
        tick_size=1.0,
        market_data_status=DataStatus.LIVE,
        features={"ema_9": 5840.0, "ema_20": 5820.0, "ema_slope_20": 2.0, "rsi_14": 62.0},
    )
    outputs, ensemble = mgr.run_all(ctx)
    pkt = build_decision_packet(
        instrument="CRUDEOIL",
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        expiry="2026-12-18",
        market_snapshot_id="snap_1",
        market_data_status=DataStatus.LIVE,
        market_regime="trending_up",
        outputs=outputs,
        ensemble=ensemble,
        news_events=[],
        key_features={"ema_9": 5840.0},
    )

    # Malformed JSON from LLM -> NO_TRADE fallback
    def bad_json(_req):
        return httpx.Response(200, json={"choices": [{"message": {"content": "{not-valid-json"}}]})

    llm_settings = test_settings.model_copy(update={"llm_enabled": True, "llm_base_url": "https://llm.local/v1", "llm_model": "test"})
    orch = ResearchOrchestrator(llm_settings, llm=OpenAICompatibleLLMAdapter(llm_settings, transport=httpx.MockTransport(bad_json)))
    dec, run = await orch.decide(pkt)
    assert dec.decision == DecisionAction.NO_TRADE
    assert run.fallback_engaged is True

    # LLM trying to originate/flip a BUY (0.76) against NEUTRAL quant ensemble -> stripped & blocked to NO_TRADE
    def rogue_llm(_req):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"decision":"BUY","instrument":"CRUDEOIL","decision_confidence":0.76,"confidence_type":"calibrated","thesis_summary":"Rogue LLM call","supporting_signal_ids":["'
                            + pkt.signal_ids[0]
                            + '"]}'
                        }
                    }
                ]
            },
        )

    neutral_pkt = pkt.model_copy(update={"ensemble_direction": "NEUTRAL"})
    orch_rogue = ResearchOrchestrator(llm_settings, llm=OpenAICompatibleLLMAdapter(llm_settings, transport=httpx.MockTransport(rogue_llm)))
    dec_rogue, _ = await orch_rogue.decide(neutral_pkt)
    assert dec_rogue.decision == DecisionAction.NO_TRADE
    assert dec_rogue.decision_confidence is None


def test_risk_engine_unconfigured_and_four_rules(test_settings: Settings):
    contract = _sample_contract()
    r_ctx = RiskContext(
        instrument="CRUDEOIL",
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        expiry="2026-12-18",
        side=OrderSide.BUY,
        data_status="LIVE",
        data_age_seconds=1.0,
        is_authentic_market_data=True,
        reference_price=5840.0,
        proposed_stop=5830.0,  # 10 points stop
        proposed_target=5870.0,  # 30 points target -> 1:3 R:R
    )
    # Unconfigured limits -> BLOCK, 0 lots
    engine_unconf = RiskEngine(test_settings)
    dec_block = engine_unconf.evaluate(ctx=r_ctx, contract=contract)
    assert dec_block.verdict == RiskVerdict.BLOCK
    assert dec_block.sizing.lots == 0

    # Rule 01-04: ₹1,00,000 total -> ₹50,000 active, ₹1,000 (2%) daily loss
    # ₹1,000 / (10 pts * 100 BBL) = 1 lot CRUDEOIL
    conf = test_settings.model_copy(
        update={
            "risk_capital_inr": 100_000.0,
            "risk_max_open_positions": 2,
            "risk_max_lots_per_order": 5,
            "risk_use_half_capital_rule": True,
            "risk_min_reward_risk_ratio": 3.0,
        }
    )
    engine_conf = RiskEngine(conf)
    dec_pass = engine_conf.evaluate(ctx=r_ctx, contract=contract)
    assert dec_pass.verdict == RiskVerdict.PASS
    assert dec_pass.sizing.lots == 1
    assert dec_pass.sizing.max_trade_risk_inr == 1_000.0

    # Rule 04: 1:2 R:R must be BLOCKED
    bad_rr = r_ctx.model_copy(update={"proposed_target": 5860.0})
    dec_rr = engine_conf.evaluate(ctx=bad_rr, contract=contract)
    assert dec_rr.verdict == RiskVerdict.BLOCK
    assert "reward_risk_threshold" in dec_rr.failed_rules

    # Rule 02: Screen Off lockout when today's loss hits -₹1,000
    screen_off_ctx = r_ctx.model_copy(update={"realized_pnl_today_inr": -1_000.0})
    dec_off = engine_conf.evaluate(ctx=screen_off_ctx, contract=contract)
    assert dec_off.verdict == RiskVerdict.BLOCK
    assert "daily_loss_limit" in dec_off.failed_rules


async def test_paper_broker_idempotency_approval_hash_and_live_block(test_settings: Settings):
    broker = PaperBroker(test_settings)
    req = OrderRequest(
        instrument="CRUDEOIL",
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        expiry="2026-12-18",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        lots=2,
        reference_price=5840.0,
        idempotency_key="idem-1",
        origin=OrderOrigin.PAPER,
    )
    h = req.ticket_hash()
    rec1 = await broker.place_order(req, approval_hash=h, market_ask=5841.0)
    rec2 = await broker.place_order(req, approval_hash=h, market_ask=5841.0)
    assert rec1.client_order_id == rec2.client_order_id
    assert len(await broker.get_trades()) == 2  # partial fill split for 2 lots

    with pytest.raises(ValidationFailure):
        await broker.place_order(req, approval_hash="tampered-hash", market_ask=5841.0)

    live_req = req.model_copy(update={"origin": OrderOrigin.LIVE, "idempotency_key": "idem-live"})
    with pytest.raises(ExecutionDisabled):
        await broker.place_order(live_req)

    # Ledger governance: requires human approver
    ledger = ResultLedger()
    m = ledger.register_model("logistic_v1", "1.0.0")
    with pytest.raises(ValueError):
        ledger.promote_model(m.model_id, approved_by="", reason="auto")
    prom = ledger.promote_model(m.model_id, approved_by="owner", reason="Walk-forward verified")
    assert prom.to_stage.value == "CHAMPION"
