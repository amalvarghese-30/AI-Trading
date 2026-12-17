"""Phase 9 integration tests: operational control plane, contract sync, news sources, and EOD synthesis."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from apps.api.main import create_app
from apps.api.state import AppContainer
from packages.common.settings import Settings
from packages.db.models import Contract, ContractExpiry, DailyReportRow, OrderRow
from packages.schemas.enums import TradingMode
from services.news_intelligence.pipeline import NewsArchive
from services.news_intelligence.sources import poll_official_feeds
from services.operations.supervisor import (
    OperationalSupervisor,
    ServiceStatus,
    generate_eod_synthesis_report,
    sync_contracts_to_db,
)


def _test_settings(tmp_path: Path, **overrides) -> Settings:
    db_path = tmp_path / "phase9_test.db"
    base = dict(
        _env_file=None,
        app_env="test",
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        market_data_mode="fixture",
        database_url=f"sqlite+pysqlite:///{db_path}",
        session_secret="phase9-test-secret",
        owner_password="owner-test-password",
        researcher_password="researcher-test-password",
        viewer_password="viewer-test-password",
        news_collection_enabled=False,
        llm_enabled=False,
        risk_capital_inr=100_000.0,
        risk_max_risk_per_trade_inr=1_000.0,
        risk_max_daily_loss_inr=1_000.0,
        risk_max_weekly_loss_inr=3_000.0,
        risk_max_open_positions=2,
        risk_max_lots_per_order=2,
        risk_max_gross_exposure_inr=200_000.0,
        risk_min_reward_risk_ratio=3.0,
        risk_max_spread_ticks=5.0,
    )
    base.update(overrides)
    return Settings(**base)


def test_1_supervisor_blocks_live_without_mcx_credentials(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path, market_data_mode="live", mcx_internal_api_key=None)
    sup = OperationalSupervisor(cfg)
    assert sup._services["market_feed_rest"].status == ServiceStatus.BLOCKED_BY_CONFIGURATION.value
    assert sup._services["market_feed_ws"].status == ServiceStatus.BLOCKED_BY_CONFIGURATION.value
    assert sup._services["options_collector"].status == ServiceStatus.BLOCKED_BY_CONFIGURATION.value


def test_2_supervisor_transitions_degraded_failed_and_overrides(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path)
    container = AppContainer.create(cfg)
    sup = container.supervisor
    sup.set_enabled("news_intelligence", True)
    for _ in range(4):
        sup.mark_attempt("news_intelligence", success=False, error="timeout")
    assert sup._services["news_intelligence"].status == ServiceStatus.DEGRADED.value
    sup.mark_attempt("news_intelligence", success=False, error="timeout")
    assert sup._services["news_intelligence"].status == ServiceStatus.FAILED.value

    sup.persist_control_override(container.db, "shadow_observer", True, actor="owner")
    overrides = sup.load_control_overrides(container.db)
    assert overrides["shadow_observer"]["enabled"] is True

    sup.persist_worker_snapshot(container.db)
    snap = sup.snapshot(container.db, container=container)
    assert snap["safety_boundary"]["trading_mode"] == "PAPER"
    assert snap["safety_boundary"]["live_trading_enabled"] is False
    assert snap["safety_boundary"]["paper_auto_execute"] is False
    assert snap["safety_boundary"]["execution_allowed"] is False


def test_3_api_services_control_and_rbac(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path)
    app = create_app(cfg)
    client = TestClient(app)

    # Login as viewer -> forbidden from starting/stopping services
    r_v = client.post("/api/auth/login", json={"role": "viewer", "password": "viewer-test-password"})
    assert r_v.status_code == 200
    assert client.post("/api/system/services/shadow_observer/start").status_code == 403

    # Login as owner -> can list and control services
    r_o = client.post("/api/auth/login", json={"role": "owner", "password": "owner-test-password"})
    assert r_o.status_code == 200

    svcs = client.get("/api/system/services")
    assert svcs.status_code == 200
    assert len(svcs.json()["services"]) >= 12

    start_res = client.post("/api/system/services/shadow_observer/start")
    assert start_res.status_code == 200
    assert start_res.json()["service"]["enabled"] is True

    stop_res = client.post("/api/system/services/shadow_observer/stop")
    assert stop_res.status_code == 200
    assert stop_res.json()["service"]["enabled"] is False

    # Non-controllable service or invalid action -> 422
    assert client.post("/api/system/services/api_service/stop").status_code == 422
    assert client.post("/api/system/services/shadow_observer/bogus").status_code == 422


def test_4_contract_sync_and_eod_synthesis_no_orders(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path)
    container = AppContainer.create(cfg)
    sync_res = asyncio.run(sync_contracts_to_db(container.db, container.market_port, ["CRUDEOIL"]))
    assert sync_res["contracts_upserted"] >= 1

    with container.db.session() as s:
        assert s.query(Contract).count() >= 1
        assert s.query(ContractExpiry).count() >= 0

    rep = generate_eod_synthesis_report(container.db, cfg, "CRUDEOIL")
    assert rep["source_label"] == "EOD_SYNTHESIS"
    assert rep["execution_allowed"] is False
    assert rep["decision"] == "NO_TRADE"
    assert rep["live_trading_enabled"] is False

    with container.db.session() as s:
        assert s.query(DailyReportRow).count() == 1
        assert s.query(OrderRow).count() == 0


def test_5_news_poll_handles_rss_html_and_json_api(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path, news_collection_enabled=True)
    archive = NewsArchive()

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "mcxindia.com" in url:
            html = '<html><body><a href="/circulars/crude-margin-01">MCX Crude Oil Margin Revision Circular 2026</a></body></html>'
            return httpx.Response(200, text=html)
        if "open-meteo.com" in url:
            return httpx.Response(
                200,
                json={"current": {"time": "2026-12-18T00:00", "temperature_2m": 21.5, "wind_speed_10m": 18.2}},
            )
        if "eia.gov" in url:
            rss = """<?xml version="1.0"?><rss version="2.0"><channel>
            <item><title>EIA Crude Inventories Fall</title><link>https://www.eia.gov/today/1</link><description>Stocks fell 2m bbl</description></item>
            </channel></rss>"""
            return httpx.Response(200, text=rss)
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(_handler)
    added = asyncio.run(poll_official_feeds(cfg, archive, transport=transport))
    assert added >= 3
    health = getattr(archive, "_source_health", {})
    assert health["mcx_circulars"]["status"] == "HEALTHY"
    assert health["open_meteo"]["status"] == "HEALTHY"
    assert health["eia_petroleum"]["status"] == "HEALTHY"
    assert health["rigzone_latest"]["status"] == "DISABLED"
