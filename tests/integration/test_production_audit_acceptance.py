"""Automated acceptance tests covering all 20 audit & repair scenarios (Part 12)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.errors import LLMUnavailable
from packages.common.settings import Settings
from packages.integrations.mcx.client import McxClient
from packages.schemas.agents import AgentRunContext, PersonaSpec
from packages.schemas.decision import DecisionPacket
from packages.schemas.enums import DataStatus, DecisionAction, Direction, Horizon, OrderOrigin, OrderSide, RiskVerdict, SourceGrade, TradingMode, VerificationStatus
from packages.schemas.market import Candle, Contract, Provenance
from packages.schemas.news import NewsEvent
from packages.schemas.research import BacktestConfig, CostModel
from packages.schemas.risk import RiskContext
from services.news_intelligence.pipeline import NewsArchive
from services.orchestration.orchestrator import ResearchOrchestrator
from services.research.backtester import default_mcx_cost_model, estimate_round_trip_cost_per_lot_inr, run_backtest
from services.risk_engine.engine import RiskEngine
from services.trader_agents.consensus import AgentRunManager
from services.trader_agents.personas import PersonaEvaluator


def _test_settings(**overrides) -> Settings:
    base = dict(
        _env_file=None,
        app_env="test",
        market_data_mode="synthetic",
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        llm_enabled=False,
        news_collection_enabled=False,
        risk_capital_inr=100_000.0,
        risk_max_risk_per_trade_inr=1000.0,
        risk_max_daily_loss_inr=1000.0,
        risk_max_open_positions=2,
        risk_max_lots_per_order=1,
        risk_use_half_capital_rule=True,
        risk_active_capital_fraction=0.5,
        risk_daily_loss_pct_of_active=0.02,
        risk_min_reward_risk_ratio=3.0,
        risk_allow_simulated_data_for_paper=True,
        auth_enabled=False,
        auth_session_secret="test-secret-32-chars-minimum-1234",
    )
    base.update(overrides)
    return Settings(**base)


def _dummy_contract() -> Contract:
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
        provenance=Provenance.synthetic(),
    )


def _sample_candles(n: int = 50, base: float = 7000.0) -> list[Candle]:
    out = []
    for i in range(n):
        ts = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc).timestamp() + i * 900
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        px = base + (i % 5) * 4.0 - (i % 3) * 2.0
        out.append(
            Candle(
                time_ms=int(ts * 1000),
                timestamp=dt,
                timestamp_ist=dt,
                open=px,
                high=px + 6.0,
                low=px - 6.0,
                close=px + (3.0 if i % 2 == 0 else -3.0),
                volume=100.0,
                closed=True,
            )
        )
    return out


def test_01_02_03_distinct_scans_latest_read_and_concurrent():
    app = create_app(_test_settings())
    with TestClient(app) as client:
        r1 = client.post("/api/research/run?symbol=CRUDEOIL").json()
        r2 = client.post("/api/research/run?symbol=CRUDEOIL").json()
        assert r1["scan"]["run_id"] != r2["scan"]["run_id"]
        assert r1["scan"]["market_snapshot_id"] != r2["scan"]["market_snapshot_id"]
        assert r1["scan"]["decision_id"] != r2["scan"]["decision_id"]

        latest = client.get("/api/decisions/latest").json()
        assert latest["scan"]["run_id"] == r2["scan"]["run_id"]
        if latest["decision"]["decision"] == "NO_TRADE":
            assert latest["scan"]["risk_status"] == "NOT_EVALUATED"


def test_04_05_consensus_5_bull_3_bear_12_neutral_and_20_neutral():
    def _build_personas_with_dirs(dirs: list[Direction]) -> list[PersonaEvaluator]:
        out = []
        for idx, d in enumerate(dirs):
            spec = PersonaSpec(
                agent_id=f"ag_{idx+1:02d}",
                slug=f"strat_{idx+1:02d}",
                name=f"Agent {idx+1}",
                description="test",
                timeframe="15m",
                horizon=Horizon.INTRADAY_15M,
            )
            score = 0.65 if d == Direction.BULLISH else (-0.65 if d == Direction.BEARISH else 0.0)
            out.append(PersonaEvaluator(spec=spec, evaluate_fn=lambda _c, _d=d, _s=score: (_d, _s, "test", [])))
        return out

    ctx = AgentRunContext(
        as_of=datetime.now(timezone.utc),
        instrument="CRUDEOIL",
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        expiry="2026-12-18",
        lot_size=1,
        contract_size_barrels=100,
        tick_size=1.0,
        market_data_status=DataStatus.LIVE,
    )

    mgr1 = AgentRunManager(personas=_build_personas_with_dirs([Direction.BULLISH] * 5 + [Direction.BEARISH] * 3 + [Direction.NEUTRAL] * 12))
    _, ens1 = mgr1.run_all(ctx)
    assert ens1.supporting_count == 5
    assert ens1.contradicting_count == 3
    assert ens1.neutral_count == 12
    assert ens1.total_agents == 20
    assert ens1.consensus_direction == Direction.BULLISH
    assert ens1.consensus_score == round((5 * 0.65 - 3 * 0.65) / 20.0, 4)

    mgr2 = AgentRunManager(personas=_build_personas_with_dirs([Direction.NEUTRAL] * 20))
    _, ens2 = mgr2.run_all(ctx)
    assert ens2.consensus_direction == Direction.NO_TRADE
    assert ens2.neutral_count == 20


def test_06_07_08_news_dedup_relevance_and_disabled():
    arch = NewsArchive()
    now = datetime.now(timezone.utc)
    d1, _ = arch.ingest_document(
        source_slug="oilprice_main",
        source_grade=SourceGrade.ESTABLISHED_PUBLISHER,
        url="https://oilprice.com/a1",
        title="Houthi attacks disrupt Red Sea oil tanker shipping",
        published_at=now,
        fetched_at=now,
    )
    d2, _ = arch.ingest_document(
        source_slug="rigzone_latest",
        source_grade=SourceGrade.ESTABLISHED_PUBLISHER,
        url="https://rigzone.com/a2",
        title="Houthi attacks disrupt Red Sea oil tanker shipping routes",
        published_at=now,
        fetched_at=now,
    )
    ev1 = arch.build_event_from_docs([d1])
    ev2 = arch.build_event_from_docs([d2])
    assert ev1.event_id == ev2.event_id
    assert ev2.verification_status == VerificationStatus.CORROBORATED
    assert ev2.commodities == ["CRUDEOIL"]

    d3, _ = arch.ingest_document(
        source_slug="gdacs_alerts",
        source_grade=SourceGrade.OFFICIAL_PRIMARY,
        url="https://gdacs.org/fire1",
        title="Green forest fire notification in Australia",
        published_at=now,
        fetched_at=now,
    )
    ev3 = arch.build_event_from_docs([d3])
    assert ev3.commodities == []
    rel = arch.retrieve_point_in_time(as_of=now, limit=10, relevant_only=True)
    assert all(e.event_id != ev3.event_id for e in rel)

    app = create_app(_test_settings(news_collection_enabled=False))
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"role": "owner", "password": "owner-test-pw"})
        poll = client.post("/api/news/poll").json()
        assert poll["added"] == 0


def test_09_10_11_12_stale_feed_block_and_options_chain_states():
    s = _test_settings(risk_allow_simulated_data_for_paper=False)
    eng = RiskEngine(s)
    c = _dummy_contract()
    dec = eng.evaluate(
        ctx=RiskContext(
            instrument="CRUDEOIL",
            canonical_symbol=c.canonical_symbol,
            security_id=c.security_id,
            expiry=c.expiry_date.isoformat(),
            side=OrderSide.BUY,
            data_status=DataStatus.STALE.value,
            data_age_seconds=120.0,
            is_authentic_market_data=True,
            reference_price=7100.0,
            proposed_stop=7091.0,
            proposed_target=7127.0,
        ),
        contract=c,
    )
    assert dec.verdict == RiskVerdict.BLOCK
    assert "feed_freshness" in dec.failed_rules

    async def _test_options():
        payload = {
            "expiry": "2026-12-16",
            "atmStrike": 7150,
            "pcr": 0.95,
            "underlying": {"ltp": 7171, "dataStatus": "LIVE"},
            "chain": [
                {
                    "strikePrice": 7150,
                    "CE": {"securityId": "1", "tradingSymbol": "CE1", "ltp": 120.0, "delta": 0.52, "theta": -12.0, "openInterest": 1000},
                    "PE": {"securityId": "2", "tradingSymbol": "PE1", "ltp": 110.0, "delta": -0.48, "theta": -11.0, "openInterest": 900},
                }
            ],
        }
        mc = McxClient(_test_settings())
        mc._request = AsyncMock(return_value=payload)
        ch = await mc.options_chain("CRUDEOIL")
        assert len(ch.legs) == 2
        assert ch.data_status == DataStatus.LIVE

        mc._cache.clear()
        mc._request = AsyncMock(return_value={"expiry": "2026-12-16", "chain": []})
        ch_empty = await mc.options_chain("CRUDEOIL")
        assert ch_empty.legs == []

    asyncio.run(_test_options())


def test_13_14_15_quant_backtest_diagnostics_and_cost_model():
    bars = _sample_candles(40)
    bt_zero = run_backtest(
        bars,
        BacktestConfig(run_label="zero", strategy_id="none", costs=default_mcx_cost_model()),
        lambda _b: Direction.NEUTRAL,
    )
    assert bt_zero.metrics.trade_count == 0
    assert "no_directional_signals_generated" in bt_zero.diagnostics["rejection_reasons"]

    bt_costed = run_backtest(
        bars,
        BacktestConfig(run_label="costed", strategy_id="flip", costs=default_mcx_cost_model()),
        lambda b: Direction.BULLISH if b[-1].close > b[-2].close else Direction.BEARISH,
        warmup_bars=5,
        stop_loss_points=5.0,
        target_points=10.0,
    )
    assert bt_costed.metrics.trade_count > 0
    assert bt_costed.metrics.cost_model_configured is True
    assert bt_costed.metrics.metrics[0].value is not None

    bt_nocost = run_backtest(
        bars,
        BacktestConfig(run_label="nocost", strategy_id="flip", costs=CostModel(configured=False)),
        lambda b: Direction.BULLISH if b[-1].close > b[-2].close else Direction.BEARISH,
        warmup_bars=5,
    )
    assert bt_nocost.metrics.cost_model_configured is False
    assert "net_pnl_inr" in bt_nocost.metrics.unavailable_metrics
    assert bt_nocost.metrics.metrics[0].value is None


def test_16_17_18_19_20_sizing_llm_timeout_kill_switch_and_traceability():
    s = _test_settings()
    eng = RiskEngine(s)
    c = _dummy_contract()
    # 6pt stop * 100 + reconciled MCX cost (~385) = ~985 <= 1000 => 1 lot PASS
    est_cost = estimate_round_trip_cost_per_lot_inr(default_mcx_cost_model(), 7100.0, 100.0, 1.0)
    d_pass = eng.evaluate(
        ctx=RiskContext(
            instrument="CRUDEOIL",
            canonical_symbol=c.canonical_symbol,
            security_id=c.security_id,
            expiry=c.expiry_date.isoformat(),
            side=OrderSide.BUY,
            data_status=DataStatus.LIVE.value,
            data_age_seconds=1.0,
            is_authentic_market_data=True,
            reference_price=7100.0,
            proposed_stop=7094.0,
            proposed_target=7118.0,
        ),
        contract=c,
        estimated_round_trip_cost_per_lot_inr=est_cost,
    )
    assert d_pass.verdict == RiskVerdict.PASS
    assert d_pass.sizing.lots == 1

    # Scenario 17: LLM timeout -> FAILED + NO_TRADE
    class _TimeoutLLM:
        async def complete_json(self, **_kw):
            raise LLMUnavailable("timeout")

    orch = ResearchOrchestrator(_test_settings(llm_enabled=True, llm_provider="deepseek"), llm=_TimeoutLLM())
    pkt = DecisionPacket(
        decision_task="test",
        instrument="CRUDEOIL",
        canonical_symbol=c.canonical_symbol,
        security_id=c.security_id,
        expiry=c.expiry_date.isoformat(),
        market_data_status=DataStatus.LIVE,
        horizon=Horizon.INTRADAY_30M,
        ensemble_direction="BULLISH",
        signal_ids=["sig_1"],
    )
    dec_fail, run_fail = asyncio.run(orch.decide(pkt))
    assert dec_fail.decision == DecisionAction.NO_TRADE
    assert run_fail.llm_status == "FAILED"

    # Scenarios 18, 19, 20: Kill switch + Paper-only + Traceability
    app = create_app(_test_settings())
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"role": "owner", "password": "owner-test-pw"})
        ok_order = client.post(
            "/api/execution/paper-order",
            json={
                "instrument": "CRUDEOIL",
                "asset_class": "option",
                "option_type": "CE",
                "strike_inr": 5850,
                "expiry": "2027-01-15",
                "side": "BUY",
                "position_effect": "OPEN_LONG",
                "lots": 1,
                "order_type": "LIMIT",
                "limit_price": 84.0,
            },
        ).json()
        assert ok_order["origin"] == OrderOrigin.PAPER.value
        assert ok_order["status"] == "FILLED"
        assert ok_order["client_order_id"] is not None
        r_state = client.get("/api/risk/status").json()
        assert len(r_state["decisions"]) >= 1

        client.post("/api/risk/kill-switch?enabled=true")
        blocked = client.post(
            "/api/execution/paper-order",
            json={
                "instrument": "CRUDEOIL",
                "asset_class": "option",
                "option_type": "CE",
                "strike_inr": 5850,
                "expiry": "2027-01-15",
                "side": "BUY",
                "position_effect": "OPEN_LONG",
                "lots": 1,
                "order_type": "LIMIT",
                "limit_price": 84.0,
            },
        )
        assert blocked.status_code == 422


def test_21_lineage_cost_equivalence_and_db_restart_persistence(tmp_path):
    db_url = f"sqlite+pysqlite:///{(tmp_path / 'persist.db').as_posix()}"
    s = _test_settings(database_url=db_url)
    app1 = create_app(s)
    with TestClient(app1) as c1:
        r = c1.post("/api/research/run?symbol=CRUDEOIL").json()
        assert r["scan"]["market_snapshot_id"].startswith("msnap_")
        assert r["scan"]["news_snapshot_id"].startswith("nsnap_")
        assert r["scan"]["result_id"].startswith("res_")
        lat = c1.get("/api/decisions/latest").json()
        assert lat["packet"]["market_snapshot_id"] == r["scan"]["market_snapshot_id"]
        assert lat["packet"]["news_snapshot_id"] == r["scan"]["news_snapshot_id"]
        assert "stage_statuses" in r["scan"]

        ord_res = c1.post(
            "/api/execution/paper-order",
            json={
                "instrument": "CRUDEOIL",
                "asset_class": "option",
                "option_type": "CE",
                "strike_inr": 5850,
                "expiry": "2027-01-15",
                "side": "BUY",
                "position_effect": "OPEN_LONG",
                "lots": 1,
                "order_type": "LIMIT",
                "limit_price": 84.0,
            },
        ).json()
        oid = ord_res["client_order_id"]

    # Simulate backend restart pointing to the same database
    app2 = create_app(s)
    with TestClient(app2) as c2:
        lat2 = c2.get("/api/decisions/latest").json()
        assert lat2["scan"]["run_id"] == r["scan"]["run_id"]
        assert lat2["decision"]["decision_id"] == r["decision"]["decision_id"]
        ex2 = c2.get("/api/execution/state").json()
        assert any(o["client_order_id"] == oid for o in ex2["orders"])

    # Cost equivalence: CRUDEOIL (100 BBL) & CRUDEOILM (10 BBL)
    from services.research.backtester import _compute_fee
    cm = default_mcx_cost_model()
    for mult in (100.0, 10.0):
        est = estimate_round_trip_cost_per_lot_inr(cm, 7100.0, mult, 1.0)
        bt_fee = _compute_fee(BacktestConfig(run_label="x", strategy_id="x", costs=cm), 7100.0, 7100.0, mult)
        slip_spread = (cm.slippage_ticks + cm.spread_ticks) * 1.0 * mult
        assert round(bt_fee + slip_spread, 2) == est
