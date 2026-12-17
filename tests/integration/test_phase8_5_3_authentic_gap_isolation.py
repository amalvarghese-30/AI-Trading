"""Phase 8.5.3 regression tests: authentic-only gap diagnostics isolation."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode
from packages.db.base import Database
from packages.db.models import Contract as ContractRow, MarketCandle, OrderRow
from packages.integrations.mcx.fixture import FixtureAdapter
from packages.integrations.mcx.synthetic import SyntheticMarketDataAdapter
from packages.schemas.enums import DataMode
from services.market_data.contract_calendar import evaluate_multi_expiry_readiness


def _settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{(tmp_path / 'p853.db').as_posix()}",
        market_data_mode="fixture",
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        shadow_observer_enabled=False,
        tick_recorder_enabled=False,
        options_collector_enabled=False,
    )


def _seed_contract(db: Database, cid: str = "c1", sec_id: str = "576264", can_sym: str = "CRUDEOIL@2026-12-18") -> None:
    with db.session() as s:
        s.add(
            ContractRow(
                id=cid,
                security_id=sec_id,
                underlying_symbol="CRUDEOIL",
                trading_symbol=can_sym.replace("@", ""),
                canonical_symbol=can_sym,
                expiry_date=date(2026, 12, 18),
                expiry_month="2026-12",
                contract_size_barrels=100,
                tick_size_paise=100,
                tick_size_inr=1.0,
            )
        )


def _add_bar(db: Database, bar_id: str, ts: datetime, *, data_mode: str, provider: str, sec_id: str = "576264", can_sym: str = "CRUDEOIL@2026-12-18") -> None:
    with db.session() as s:
        s.add(
            MarketCandle(
                id=bar_id,
                symbol="CRUDEOIL",
                canonical_symbol=can_sym,
                security_id=sec_id,
                timeframe="15m",
                open_time=ts,
                close_time=ts + timedelta(minutes=15),
                open=6000.0,
                high=6005.0,
                low=5995.0,
                close=6001.0,
                volume=100,
                closed=True,
                locally_built=False,
                data_status="HISTORICAL",
                data_mode=data_mode,
                provider=provider,
            )
        )


def test_1_contradictory_rows_cannot_bridge_live_upstream_gaps(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db)
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)

    # Authentic LIVE_UPSTREAM at T0 and T0+45m (2 missing bars), with contradictory LIVE_UPSTREAM/mcx-fixture at +15m and +30m
    _add_bar(db, "a0", t0, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _add_bar(db, "bad1", t0 + timedelta(minutes=15), data_mode=DataMode.LIVE_UPSTREAM.value, provider=FixtureAdapter.readonly_provider_name)
    _add_bar(db, "bad2", t0 + timedelta(minutes=30), data_mode=DataMode.LIVE_UPSTREAM.value, provider=FixtureAdapter.readonly_provider_name)
    _add_bar(db, "a3", t0 + timedelta(minutes=45), data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    inv = res["inventory"]
    assert inv["authentic_intraday_gap_bars"] == 2
    assert inv["live_intraday_gap_bars"] == 2
    # Combined stored-row stream (LIVE_UPSTREAM) sees 4 contiguous timestamps -> intraday_gap_bars == 0
    assert inv["intraday_gap_bars"] == 0
    assert inv["authentic_bars"] == 2
    assert inv["unknown_provenance_bars"] == 2


def test_2_recorded_fixture_rows_cannot_bridge_authentic_gaps(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db)
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)

    _add_bar(db, "a0", t0, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _add_bar(db, "rf1", t0 + timedelta(minutes=15), data_mode=DataMode.RECORDED_FIXTURE.value, provider=FixtureAdapter.readonly_provider_name)
    _add_bar(db, "rf2", t0 + timedelta(minutes=30), data_mode=DataMode.RECORDED_FIXTURE.value, provider=FixtureAdapter.readonly_provider_name)
    _add_bar(db, "a3", t0 + timedelta(minutes=45), data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")

    inv = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")["inventory"]
    assert inv["authentic_intraday_gap_bars"] == 2
    assert inv["live_intraday_gap_bars"] == 2


def test_3_synthetic_demo_rows_cannot_bridge_authentic_gaps(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db)
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)

    _add_bar(db, "a0", t0, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _add_bar(db, "sd1", t0 + timedelta(minutes=15), data_mode=DataMode.SYNTHETIC_DEMO.value, provider=SyntheticMarketDataAdapter.readonly_provider_name)
    _add_bar(db, "sd2", t0 + timedelta(minutes=30), data_mode=DataMode.SYNTHETIC_DEMO.value, provider=SyntheticMarketDataAdapter.readonly_provider_name)
    _add_bar(db, "a3", t0 + timedelta(minutes=45), data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")

    inv = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")["inventory"]
    assert inv["authentic_intraday_gap_bars"] == 2
    assert inv["live_intraday_gap_bars"] == 2


def test_4_imported_rows_cannot_bridge_authentic_gaps(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db)
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)

    _add_bar(db, "a0", t0, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _add_bar(db, "im1", t0 + timedelta(minutes=15), data_mode=DataMode.IMPORTED.value, provider="csv_import")
    _add_bar(db, "im2", t0 + timedelta(minutes=30), data_mode=DataMode.IMPORTED.value, provider="csv_import")
    _add_bar(db, "a3", t0 + timedelta(minutes=45), data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")

    inv = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")["inventory"]
    assert inv["authentic_intraday_gap_bars"] == 2
    assert inv["live_intraday_gap_bars"] == 2


def test_5_unknown_provenance_cannot_bridge_authentic_gaps(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db)
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)

    _add_bar(db, "a0", t0, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _add_bar(db, "u1", t0 + timedelta(minutes=15), data_mode="UNRECOGNIZED_MODE", provider="other")
    _add_bar(db, "u2", t0 + timedelta(minutes=30), data_mode="UNRECOGNIZED_MODE", provider="other")
    _add_bar(db, "a3", t0 + timedelta(minutes=45), data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")

    inv = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")["inventory"]
    assert inv["authentic_intraday_gap_bars"] == 2
    assert inv["live_intraday_gap_bars"] == 2


def test_6_local_capture_contributes_to_authentic_gaps_not_live_gaps(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db)
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)

    _add_bar(db, "lc0", t0, data_mode=DataMode.LOCAL_CAPTURE.value, provider="angelone")
    _add_bar(db, "bad1", t0 + timedelta(minutes=15), data_mode=DataMode.LOCAL_CAPTURE.value, provider="mcx-synthetic-demo")
    _add_bar(db, "lc2", t0 + timedelta(minutes=30), data_mode=DataMode.LOCAL_CAPTURE.value, provider="angelone")

    inv = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")["inventory"]
    assert inv["authentic_intraday_gap_bars"] == 1
    assert inv["live_intraday_gap_bars"] == 0


def test_7_no_false_gap_when_authentic_stream_contiguous_with_interleaved_non_authentic(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db)
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)

    for i in range(4):
        ts = t0 + timedelta(minutes=15 * i)
        _add_bar(db, f"a_{i}", ts, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
        _add_bar(db, f"f_{i}", ts, data_mode=DataMode.RECORDED_FIXTURE.value, provider="mcx-fixture")

    inv = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")["inventory"]
    assert inv["authentic_intraday_gap_bars"] == 0
    assert inv["live_intraday_gap_bars"] == 0
    assert inv["intraday_gap_bars"] == 0
    assert inv["cross_mode_timestamp_overlaps"] == 4


def test_8_to_10_overall_diagnostics_readiness_counts_and_api_compatibility(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    db = app.state.container.db
    _seed_contract(db)
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)

    _add_bar(db, "a0", t0, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _add_bar(db, "bad1", t0 + timedelta(minutes=15), data_mode=DataMode.LIVE_UPSTREAM.value, provider="mcx-fixture")
    _add_bar(db, "a2", t0 + timedelta(minutes=30), data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")

    with TestClient(app) as client:
        r = client.get("/api/research/datasets/CRUDEOIL/15m/multi-expiry-readiness")
        assert r.status_code == 200
        body = r.json()
        assert body["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
        inv = body["inventory"]
        assert inv["distinct_real_security_ids"] == 1
        assert inv["authentic_intraday_gap_bars"] == 1
        assert inv["live_intraday_gap_bars"] == 1
        assert inv["intraday_gap_bars"] == 0
        assert inv["out_of_order_timestamps"] is None
        assert inv["ordering_status"] == "NOT_MEASURABLE_FROM_NORMALIZED_TABLE"
        c = body["contracts"][0]
        assert c["authentic_bar_count"] == 2
        assert c["authentic_sessions_ist"] == 1
        with db.session() as ses:
            assert ses.query(OrderRow).count() == 0
