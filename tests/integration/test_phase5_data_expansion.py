"""Phase 5 Market Data Expansion, Continuous Collection & Research Readiness tests."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common import timeutil
from packages.common.settings import Settings
from packages.db.base import Database
from packages.integrations.mcx.client import McxClient
from packages.schemas.enums import AssetClass, DataStatus, InstrumentRoot, OptionType, Timeframe, TradingMode
from packages.schemas.market import Candle, CandleSeries, Contract, OptionChain, OptionLeg, Provenance, WebSocketEvent
from services.market_data.backfill import HistoricalBackfillService
from services.market_data.contract_resolver import ContractResolver
from services.market_data.tick_recorder import TickRecorder
from services.research.lab import OptionsSnapshotCollector, build_daily_data_quality_report


def _settings(tmp_path, *, max_disk_mb: int = 512, disk_reserve_mb: int = 256) -> Settings:
    db_path = tmp_path / "phase5.db"
    return Settings(
        _env_file=None,
        app_env="test",
        market_data_mode="synthetic",
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        llm_enabled=False,
        news_collection_enabled=False,
        auth_enabled=False,
        database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        capture_dir=str(tmp_path / "captures"),
        tick_recorder_enabled=False,
        tick_recorder_max_disk_mb=max_disk_mb,
        tick_recorder_max_file_mb=1,
        tick_recorder_disk_reserve_mb=disk_reserve_mb,
    )


def _candles(start: datetime, count: int, step_min: int = 15) -> list[Candle]:
    out = []
    for i in range(count):
        ts = start + timedelta(minutes=step_min * i)
        px = 7000.0 + i * 0.5
        out.append(
            Candle(
                time_ms=int(ts.timestamp() * 1000),
                timestamp=ts,
                timestamp_ist=timeutil.to_ist(ts),
                open=px,
                high=px + 5.0,
                low=px - 5.0,
                close=px + 1.0,
                volume=100 + i,
            )
        )
    return out


def test_mcx_client_history_candles_passes_from_to_and_use_cache(tmp_path):
    s = _settings(tmp_path)
    client = McxClient(s)
    captured = {}

    async def fake_request(method, path, params=None):
        captured["method"] = method
        captured["path"] = path
        captured["params"] = params or {}
        return {
            "symbol": "CRUDEOIL",
            "timeframe": "15m",
            "candles": [
                {
                    "timestamp": "2026-11-20T09:00:00+00:00",
                    "open": 7000,
                    "high": 7010,
                    "low": 6995,
                    "close": 7005,
                    "volume": 50,
                }
            ],
        }

    client._request = fake_request  # type: ignore[method-assign]
    t1 = datetime(2026, 11, 15, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 11, 25, 0, 0, tzinfo=timezone.utc)
    res = asyncio.run(client.history_candles("CRUDEOIL", "15m", limit=500, start=t1, end=t2, use_cache=False))

    assert captured["method"] == "GET"
    assert captured["path"] == "/api/v1/history/candles/CRUDEOIL"
    assert captured["params"]["from"] == t1.isoformat()
    assert captured["params"]["to"] == t2.isoformat()
    assert captured["params"]["useCache"] == "false"
    assert len(res.candles) == 1


def test_backfill_multi_window_partial_and_validation(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()

    class MockClient:
        def __init__(self):
            self.calls = 0

        async def instrument(self, symbol):
            return Contract(
                exchange="MCX",
                exchange_segment="MCX_COMM",
                security_id="467013",
                underlying_symbol="CRUDEOIL",
                trading_symbol="CRUDEOIL18DEC26FUT",
                canonical_symbol="CRUDEOIL@2026-12-18",
                instrument_type="FUTCOM",
                asset_class=AssetClass.FUTURE,
                expiry_date=date(2026, 12, 18),
                expiry_month="2026-12",
                contract_size_barrels=100,
                tick_size_paise=100,
                tick_size_inr=1.0,
                provenance=Provenance.live(provider="angelone"),
            )

        async def history_candles(self, symbol, timeframe, limit=500, start=None, end=None, use_cache=False):
            self.calls += 1
            if self.calls == 1:
                valid = _candles(datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc), 5)
                bad_ts = datetime.now(timezone.utc) + timedelta(days=5)
                bad = Candle(
                    time_ms=int(bad_ts.timestamp() * 1000),
                    timestamp=bad_ts,
                    timestamp_ist=timeutil.to_ist(bad_ts),
                    open=7000,
                    high=7010,
                    low=6990,
                    close=7005,
                    volume=10,
                )
                return CandleSeries(
                    symbol="CRUDEOIL",
                    timeframe=Timeframe.M15,
                    data_status=DataStatus.LIVE,
                    candles=valid + [bad],
                    provenance=Provenance.live(provider="angelone"),
                )
            return CandleSeries(
                symbol="CRUDEOIL",
                timeframe=Timeframe.M15,
                data_status=DataStatus.LIVE,
                candles=[],
                provenance=Provenance.live(provider="angelone"),
            )

    mc = MockClient()
    resolver = ContractResolver(mc)  # type: ignore[arg-type]
    svc = HistoricalBackfillService(db, mc, resolver)  # type: ignore[arg-type]
    job = asyncio.run(svc.run_backfill(instrument="CRUDEOIL", timeframe="15m", days_back=45))
    assert job["status"] == "PARTIAL"
    assert job["records_inserted"] == 5
    assert job["invalid_records"] == 1
    assert "retention" in (job.get("error") or job.get("error_message") or "").lower()

    cov = svc.get_coverage()
    assert len(cov) == 1
    row = cov[0]
    assert row["candle_count"] == 5
    assert row["readiness_tier"] == "DATA_ACCUMULATING"
    assert row["calendar_span_days"] >= 0.0

    cancelled = svc.cancel_job(job["job_id"])
    assert cancelled["status"] in ("PARTIAL", "CANCELLED")


def test_tick_recorder_disk_quota_and_rotation(tmp_path):
    ev = WebSocketEvent(
        type="quote",
        symbol="CRUDEOIL",
        received_at=timeutil.now_utc(),
        payload={"ltp": 7100.0},
    )
    s_paused = _settings(tmp_path / "p1", max_disk_mb=512, disk_reserve_mb=256)
    rec = TickRecorder(s_paused)
    rec._settings.tick_recorder_max_disk_mb = 0
    rec.enable()
    asyncio.run(rec.record(ev))
    status = rec.status()
    assert status["enabled"] is False
    assert status["paused_reason"] == "disk_quota_or_reserve_reached"
    assert status["dropped_count"] == 1

    s_ok = _settings(tmp_path / "p2", max_disk_mb=512, disk_reserve_mb=256)
    rec2 = TickRecorder(s_ok)
    rec2.enable()
    asyncio.run(rec2.record(ev))
    st2 = rec2.status()
    assert st2["enabled"] is True
    assert st2["recorded_count"] == 1
    assert st2["files_count"] == 1


def test_options_snapshot_collector_duplicate_guard_and_daily_report(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()

    chain = OptionChain(
        root=InstrumentRoot.CRUDEOIL,
        expiry=date(2026, 12, 18),
        underlying_ltp=7100.0,
        data_status=DataStatus.LIVE,
        legs=[
            OptionLeg(
                strike_inr=7100.0,
                option_type=OptionType.CE,
                ltp=120.0,
                bid=119.0,
                ask=121.0,
                open_interest=500,
                volume=100,
                iv=0.35,
            )
        ],
        provenance=Provenance.live(provider="angelone"),
    )

    class MockClient:
        async def options_chain(self, symbol):
            return chain

        async def instrument(self, symbol):
            return Contract(
                exchange="MCX",
                exchange_segment="MCX_COMM",
                security_id="467013",
                underlying_symbol="CRUDEOIL",
                trading_symbol="CRUDEOIL18DEC26FUT",
                canonical_symbol="CRUDEOIL@2026-12-18",
                instrument_type="FUTCOM",
                asset_class=AssetClass.FUTURE,
                expiry_date=date(2026, 12, 18),
                expiry_month="2026-12",
                contract_size_barrels=100,
                tick_size_paise=100,
                tick_size_inr=1.0,
                provenance=Provenance.live(provider="angelone"),
            )

        async def history_candles(self, *args, **kwargs):
            return CandleSeries(symbol="CRUDEOIL", timeframe=Timeframe.M15, data_status=DataStatus.LIVE, candles=[], provenance=Provenance.live(provider="angelone"))

    mc = MockClient()
    collector = OptionsSnapshotCollector(db=db, market_port=mc, enabled=True, interval_seconds=300)
    first = asyncio.run(collector.collect_once("CRUDEOIL", force=True))
    assert first is not None
    assert first["legs"] == 1

    # Calling collect_once without force during open session in same minute skips duplicate
    now_ist = timeutil.to_ist(timeutil.now_utc())
    if now_ist.weekday() < 5 and now_ist.hour >= 9:
        second = asyncio.run(collector.collect_once("CRUDEOIL", force=False))
        assert second is not None
        assert second["status"] == "DUPLICATE_SKIPPED"

    backfill = HistoricalBackfillService(db, mc, ContractResolver(mc))  # type: ignore[arg-type]
    rec = TickRecorder(s)
    report = build_daily_data_quality_report(db, backfill, rec, collector, object())
    assert "quality_grade" in report
    assert "candle_coverage" in report
    assert "options_collector" in report


def test_phase5_api_routes(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    client = TestClient(app)

    caps = client.get("/api/history/providers/capabilities")
    assert caps.status_code == 200
    assert "provider" in caps.json()
    assert "query_params" in caps.json()

    opt_st = client.get("/api/options/collector/status")
    assert opt_st.status_code == 200
    assert opt_st.json()["enabled"] is False

    opt_start = client.post("/api/options/collector/start")
    assert opt_start.status_code == 200
    assert opt_start.json()["enabled"] is True

    opt_stop = client.post("/api/options/collector/stop")
    assert opt_stop.status_code == 200
    assert opt_stop.json()["enabled"] is False

    news_h = client.get("/api/news/sources/health")
    assert news_h.status_code == 200
    assert "sources" in news_h.json()

    ready = client.get("/api/research/readiness")
    assert ready.status_code == 200
    assert "coverage" in ready.json()

    daily = client.get("/api/research/daily-report")
    assert daily.status_code == 200
    assert "quality_grade" in daily.json()
