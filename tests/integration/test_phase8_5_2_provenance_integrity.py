"""Phase 8.5.2 regression tests: canonical DataMode / AUTHENTIC_DATA_MODES provenance integrity."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode
from packages.db.base import Database
from packages.db.models import Contract as ContractRow, MarketCandle, OrderRow
from packages.integrations.mcx.fixture import FixtureAdapter
from packages.integrations.mcx.synthetic import SyntheticMarketDataAdapter
from packages.schemas.enums import AUTHENTIC_DATA_MODES, DataMode
from services.market_data.contract_calendar import evaluate_multi_expiry_readiness


def _settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{(tmp_path / 'p852.db').as_posix()}",
        market_data_mode="fixture",
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        shadow_observer_enabled=False,
        tick_recorder_enabled=False,
        options_collector_enabled=False,
    )


def _seed_contract(db: Database, cid: str, sec_id: str, can_sym: str, expiry: date) -> None:
    with db.session() as s:
        s.add(
            ContractRow(
                id=cid,
                security_id=sec_id,
                underlying_symbol="CRUDEOIL",
                trading_symbol=can_sym.replace("@", ""),
                canonical_symbol=can_sym,
                expiry_date=expiry,
                expiry_month=expiry.strftime("%Y-%m"),
                contract_size_barrels=100,
                tick_size_paise=100,
                tick_size_inr=1.0,
            )
        )


def _seed_series(
    db: Database,
    *,
    prefix: str,
    sec_id: str,
    can_sym: str,
    start: datetime,
    days: int,
    bars_per_day: int,
    data_mode: str,
    provider: str,
    gap_after_first: bool = False,
) -> None:
    with db.session() as s:
        idx = 0
        for d in range(days):
            for b in range(bars_per_day):
                offset = 15 * b + (30 if (gap_after_first and d == 0 and b >= 1) else 0)
                ts = start + timedelta(days=d, minutes=offset)
                s.add(
                    MarketCandle(
                        id=f"{prefix}_{sec_id}_{d}_{b}_{idx}",
                        symbol="CRUDEOIL",
                        canonical_symbol=can_sym,
                        security_id=sec_id,
                        timeframe="15m",
                        open_time=ts,
                        close_time=ts + timedelta(minutes=15),
                        open=6000.0 + idx,
                        high=6005.0 + idx,
                        low=5995.0 + idx,
                        close=6001.0 + idx,
                        volume=100 + idx,
                        closed=True,
                        locally_built=False,
                        data_status="HISTORICAL",
                        data_mode=data_mode,
                        provider=provider,
                    )
                )
                idx += 1


def test_1_actual_recorded_fixture_adapter_provenance_cannot_qualify(tmp_path):
    assert DataMode.RECORDED_FIXTURE not in AUTHENTIC_DATA_MODES
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    prov = FixtureAdapter.readonly_provider_name
    assert prov == "mcx-fixture"
    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    _seed_series(db, prefix="rf1", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=3, bars_per_day=12, data_mode=DataMode.RECORDED_FIXTURE.value, provider=prov)
    _seed_series(db, prefix="rf2", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", start=t0 + timedelta(days=30), days=3, bars_per_day=12, data_mode=DataMode.RECORDED_FIXTURE.value, provider=prov)

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
    assert res["inventory"]["authentic_bars"] == 0
    assert res["inventory"]["real_bars"] == 0
    assert res["inventory"]["recorded_fixture_bars"] == 72
    assert res["inventory"]["fixture_bars"] == 72
    assert res["inventory"]["distinct_real_security_ids"] == 0
    assert all(c["authentic_bar_count"] == 0 and c["authentic_sessions_ist"] == 0 and c["has_authentic_data"] is False for c in res["contracts"])


def test_2_actual_synthetic_demo_adapter_provenance_cannot_qualify(tmp_path):
    assert DataMode.SYNTHETIC_DEMO not in AUTHENTIC_DATA_MODES
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    prov = SyntheticMarketDataAdapter.readonly_provider_name
    assert prov == "mcx-synthetic-demo"
    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    _seed_series(db, prefix="sd1", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=3, bars_per_day=12, data_mode=DataMode.SYNTHETIC_DEMO.value, provider=prov)
    _seed_series(db, prefix="sd2", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", start=t0 + timedelta(days=30), days=3, bars_per_day=12, data_mode=DataMode.SYNTHETIC_DEMO.value, provider=prov)

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
    assert res["inventory"]["authentic_bars"] == 0
    assert res["inventory"]["synthetic_demo_bars"] == 72
    assert res["inventory"]["fixture_bars"] == 72


def test_3_old_shorthand_aliases_remain_non_authentic(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    for idx, (dm, prov) in enumerate([("fixture", "fixture"), ("fixture", "test_fixture"), ("fixture", "synthetic"), ("fixture", "mock")]):
        _seed_series(db, prefix=f"sh_{idx}", sec_id="576264" if idx % 2 == 0 else "576999", can_sym="CRUDEOIL@2026-12-18" if idx % 2 == 0 else "CRUDEOIL@2027-01-19", start=t0 + timedelta(days=idx * 5), days=2, bars_per_day=10, data_mode=dm, provider=prov)

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
    assert res["inventory"]["authentic_bars"] == 0
    assert res["inventory"]["recorded_fixture_bars"] == 80


def test_4_mixed_authentic_plus_real_fixture_stays_insufficient(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    _seed_series(db, prefix="a1", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=1, bars_per_day=1, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _seed_series(db, prefix="a2", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", start=t0, days=1, bars_per_day=1, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _seed_series(db, prefix="f1", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0 + timedelta(days=1), days=3, bars_per_day=12, data_mode=DataMode.RECORDED_FIXTURE.value, provider="mcx-fixture")
    _seed_series(db, prefix="f2", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", start=t0 + timedelta(days=1), days=3, bars_per_day=12, data_mode=DataMode.SYNTHETIC_DEMO.value, provider="mcx-synthetic-demo")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "INSUFFICIENT_MULTI_EXPIRY_HISTORY"
    assert res["inventory"]["authentic_bars"] == 2
    assert all(c["authentic_bar_count"] == 1 and c["authentic_sessions_ist"] == 1 for c in res["contracts"])


def test_5_one_authentic_contract_plus_fixture_second_contract_blocked(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    _seed_series(db, prefix="a1", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=3, bars_per_day=12, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _seed_series(db, prefix="f2", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", start=t0 + timedelta(days=30), days=3, bars_per_day=12, data_mode=DataMode.RECORDED_FIXTURE.value, provider="mcx-fixture")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
    assert res["inventory"]["distinct_real_security_ids"] == 1


def test_6_authentic_modes_live_upstream_and_local_capture_qualify(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    _seed_series(db, prefix="lu", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=3, bars_per_day=12, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _seed_series(db, prefix="lc", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", start=t0 + timedelta(days=30), days=3, bars_per_day=12, data_mode=DataMode.LOCAL_CAPTURE.value, provider="angelone")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "READY_FOR_RESEARCH_VALIDATION"
    assert res["inventory"]["authentic_bars"] == 72
    assert res["inventory"]["non_authentic_bars"] == 0


def test_7_and_8_imported_and_unknown_missing_modes_cannot_qualify(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    _seed_series(db, prefix="imp", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=3, bars_per_day=12, data_mode=DataMode.IMPORTED.value, provider="csv_import")
    _seed_series(db, prefix="unk", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", start=t0 + timedelta(days=30), days=3, bars_per_day=12, data_mode="UNKNOWN_FUTURE_MODE", provider="custom")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
    assert res["inventory"]["authentic_bars"] == 0
    assert res["inventory"]["imported_bars"] == 36
    assert res["inventory"]["unknown_provenance_bars"] == 36
    # Imported/unknown-only contracts must not be mislabelled is_fixture_only
    assert all(c["is_fixture_only"] is False and c["has_authentic_data"] is False for c in res["contracts"])


def test_9_contradictory_provenance_fails_closed(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    _seed_series(db, prefix="bad1", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=3, bars_per_day=12, data_mode=DataMode.LIVE_UPSTREAM.value, provider="mcx-fixture")
    _seed_series(db, prefix="bad2", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", start=t0 + timedelta(days=30), days=3, bars_per_day=12, data_mode=DataMode.LOCAL_CAPTURE.value, provider="mcx-synthetic-demo")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
    assert res["inventory"]["authentic_bars"] == 0
    assert res["inventory"]["unknown_provenance_bars"] == 72


def test_10_canonical_conflict_isolation_vs_authentic_conflict(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    _seed_series(db, prefix="a1", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=3, bars_per_day=12, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    _seed_series(db, prefix="a2", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", start=t0 + timedelta(days=30), days=3, bars_per_day=12, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone")
    # Non-authentic rows with conflicting canonical symbol must NOT poison valid authentic contracts
    _seed_series(db, prefix="fx", sec_id="576264", can_sym="CRUDEOIL@2099-01-01", start=t0 + timedelta(days=5), days=1, bars_per_day=2, data_mode=DataMode.RECORDED_FIXTURE.value, provider="mcx-fixture")
    _seed_series(db, prefix="im", sec_id="576999", can_sym="CRUDEOIL@2099-02-01", start=t0 + timedelta(days=35), days=1, bars_per_day=2, data_mode=DataMode.IMPORTED.value, provider="csv")

    res_ok = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res_ok["readiness_state"] == "READY_FOR_RESEARCH_VALIDATION"

    # Authentic row with conflicting canonical symbol MUST trigger CONTRACT_IDENTITY_CONFLICT
    _seed_series(db, prefix="bad_auth", sec_id="576264", can_sym="CRUDEOIL@2027-01-19", start=t0 + timedelta(days=6), days=1, bars_per_day=1, data_mode=DataMode.LOCAL_CAPTURE.value, provider="angelone")
    res_bad = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res_bad["readiness_state"] == "CONTRACT_IDENTITY_CONFLICT"


def test_11_to_15_gaps_duplicates_ordering_thresholds_and_api(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    db = app.state.container.db
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))

    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
    # Live stream has 2-bar gap; fixture stream fills gap and overlaps t0; imported stream also has a gap
    _seed_series(db, prefix="live", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=1, bars_per_day=2, data_mode=DataMode.LIVE_UPSTREAM.value, provider="angelone", gap_after_first=True)
    _seed_series(db, prefix="fx", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0, days=1, bars_per_day=4, data_mode=DataMode.RECORDED_FIXTURE.value, provider="mcx-fixture")
    _seed_series(db, prefix="imp", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", start=t0 + timedelta(days=1), days=1, bars_per_day=2, data_mode=DataMode.IMPORTED.value, provider="csv", gap_after_first=True)

    with pytest.raises(ValueError, match="positive"):
        evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m", min_bars_per_contract=0)

    with TestClient(app) as client:
        r = client.get("/api/research/datasets/CRUDEOIL/15m/multi-expiry-readiness")
        assert r.status_code == 200
        body = r.json()
        inv = body["inventory"]
        assert body["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
        assert inv["authentic_intraday_gap_bars"] == 2
        assert inv["live_intraday_gap_bars"] == 2
        assert inv["intraday_gap_bars"] == 4
        assert inv["duplicate_candles"] == 0
        assert inv["cross_mode_timestamp_overlaps"] == 2
        assert inv["out_of_order_timestamps"] is None
        assert inv["ordering_status"] == "NOT_MEASURABLE_FROM_NORMALIZED_TABLE"
        with db.session() as ses:
            assert ses.query(OrderRow).count() == 0
