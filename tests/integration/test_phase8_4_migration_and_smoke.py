"""Phase 8.4 isolated migration rehearsals, shadow threshold boundaries, and smoke tests."""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode, get_settings
from packages.db.base import Database
from packages.db.models import MarketCandle, OrderRow
from services.research.phase7_validation import reconcile_shadow_outcomes
from services.research.phase8_prospective import record_idempotent_shadow_decision, shadow_readiness_summary
from packages.schemas.market import Candle


def _settings(db_path, **overrides) -> Settings:
    defaults = dict(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{db_path.as_posix()}",
        market_data_mode="fixture",
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        shadow_observer_enabled=False,
        risk_capital_inr=50000.0,
        risk_max_risk_per_trade_inr=1000.0,
        risk_max_daily_loss_inr=1000.0,
        risk_max_open_positions=2,
        risk_max_lots_per_order=1,
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _db_checksum(db_path) -> dict[str, tuple[int, str]]:
    con = sqlite3.connect(str(db_path))
    out = {}
    for tbl in ("market_candles", "contracts", "shadow_decisions"):
        rows = con.execute(f"SELECT * FROM {tbl} ORDER BY 1").fetchall()
        out[tbl] = (len(rows), hashlib.sha256(repr(rows).encode()).hexdigest()[:16])
    con.close()
    return out


def test_migration_fresh_upgrade_and_smoke(tmp_path, monkeypatch):
    db_path = tmp_path / "fresh.db"
    url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    try:
        cfg = Config("alembic.ini")
        command.upgrade(cfg, "head")
        eng = create_engine(url)
        insp = inspect(eng)
        rev = eng.connect().execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert rev == "6e0f3a2b8c04"
        assert "hypothesis_registry" in insp.get_table_names()
        shd_cols = {c["name"] for c in insp.get_columns("shadow_decisions")}
        assert {"decision_key", "security_id", "overlap_group_id"}.issubset(shd_cols)
        eng.dispose()

        # Smoke test app against disposable upgraded DB
        app = create_app(_settings(db_path))
        client = TestClient(app)
        assert client.get("/api/health").status_code == 200
        obs = client.get("/api/research/shadow/observer/status")
        assert obs.status_code == 200 and obs.json()["enabled"] is False
        sh = client.get("/api/research/shadow/status")
        assert sh.status_code == 200 and "legacy_diagnostics" in sh.json()
        bad = client.post("/api/research/shadow/record", json={"instrument": "CRUDEOIL", "timeframe": "15m", "security_id": "FAKE"})
        assert bad.status_code == 422
        with app.state.container.db.session() as s:
            assert s.query(OrderRow).count() == 0
    finally:
        get_settings.cache_clear()


def test_migration_phase7_upgrade_downgrade_reupgrade_and_sqlite_backup_restore(tmp_path, monkeypatch):
    db_path = tmp_path / "p7_upgrade.db"
    url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    try:
        cfg = Config("alembic.ini")
        command.upgrade(cfg, "4c8f1b3d9e02")

        # Seed representative Phase 7 rows (synthetic)
        con = sqlite3.connect(str(db_path))
        con.execute(
            "INSERT INTO contracts (id, security_id, underlying_symbol, trading_symbol, canonical_symbol, exchange, exchange_segment, instrument_type, asset_class, currency, expiry_date, expiry_month, lot_units, contract_size_barrels, tick_size_paise, tick_size_inr, is_active, resolved_at, data_mode, created_at) "
            "VALUES ('c1','576264','CRUDEOIL','CRUDEOIL26DEC','CRUDEOIL@2026-12-18','MCX','MCX_COMM','FUTCOM','future','INR','2026-12-18','2026-12',1,100,100,1.0,1,'2026-12-14 00:00:00','live','2026-12-14 00:00:00')"
        )
        con.execute(
            "INSERT INTO market_candles (id, symbol, canonical_symbol, security_id, timeframe, open_time, open, high, low, close, volume, closed, locally_built, data_status, data_mode, provider, ingested_at) "
            "VALUES ('m1','CRUDEOIL','CRUDEOIL@2026-12-18','576264','15m','2026-12-14 04:00:00',6000.0,6005.0,5995.0,6001.0,100,1,0,'HISTORICAL','live','angelone','2026-12-14 04:00:00')"
        )
        con.execute(
            "INSERT INTO shadow_decisions (decision_id, instrument, timeframe, regime, regime_version, direction, entry_price, cost_schedule_version, risk_verdict, feature_cutoff_at, created_at, status) "
            "VALUES ('shd_legacy_1','CRUDEOIL','15m','RANGE_BOUND','causal-regime-v1','BUY',6001.0,'mcx-crude-2026-v1','NOT_EVALUATED','2026-12-14 04:00:00','2026-12-14 04:00:00','OPEN')"
        )
        con.commit()
        con.close()

        # Disposable SQLite backup & restore checksum rehearsal
        bak_path = tmp_path / "p7_backup.db"
        restored_path = tmp_path / "p7_restored.db"
        shutil.copy2(db_path, bak_path)
        shutil.copy2(bak_path, restored_path)
        assert _db_checksum(db_path) == _db_checksum(restored_path)

        # Upgrade Phase 7 -> Phase 8 and verify legacy null-ID row survives untouched
        command.upgrade(cfg, "5d9e2c4a1f03")
        con2 = sqlite3.connect(str(db_path))
        leg = con2.execute("SELECT decision_id, security_id, decision_key, status FROM shadow_decisions WHERE decision_id='shd_legacy_1'").fetchone()
        assert leg == ("shd_legacy_1", None, None, "OPEN")
        con2.close()

        # Downgrade -> 4c8f1b3d9e02 -> Re-upgrade -> 5d9e2c4a1f03
        command.downgrade(cfg, "4c8f1b3d9e02")
        eng_d = create_engine(url)
        assert "hypothesis_registry" not in inspect(eng_d).get_table_names()
        eng_d.dispose()

        command.upgrade(cfg, "5d9e2c4a1f03")
        eng_u = create_engine(url)
        assert "hypothesis_registry" in inspect(eng_u).get_table_names()
        eng_u.dispose()
    finally:
        get_settings.cache_clear()


def test_shadow_readiness_threshold_boundaries_59_60_and_99_100(tmp_path):
    db_path = tmp_path / "thresh.db"
    db = Database(_settings(db_path))
    db.create_all()

    base = datetime(2026, 9, 1, 4, 0, tzinfo=timezone.utc)
    # Seed 1200 bars across 65 days (16 bars/day) for 576264
    candles: list[Candle] = []
    with db.session() as s:
        idx = 0
        for d in range(65):
            day_start = base + timedelta(days=d)
            for b in range(16):
                ts = day_start + timedelta(minutes=15 * b)
                px = 6000.0 + idx * 0.1
                s.add(
                    MarketCandle(
                        id=f"th_{idx}",
                        symbol="CRUDEOIL",
                        canonical_symbol="CRUDEOIL@2026-12-18",
                        security_id="576264",
                        timeframe="15m",
                        open_time=ts,
                        close_time=ts + timedelta(minutes=15),
                        open=px,
                        high=px + 4.0,
                        low=px - 3.0,
                        close=px + 1.0,
                        volume=100,
                        closed=True,
                        locally_built=False,
                        data_status="HISTORICAL",
                        data_mode="live",
                        provider="test_fixture",
                    )
                )
                candles.append(
                    Candle(
                        time_ms=int(ts.timestamp() * 1000),
                        timestamp=ts,
                        open=px,
                        high=px + 4.0,
                        low=px - 3.0,
                        close=px + 1.0,
                        volume=100,
                        closed=True,
                        security_id="576264",
                        canonical_symbol="CRUDEOIL@2026-12-18",
                    )
                )
                idx += 1

    # Record 99 non-overlapping outcomes across 59 distinct IST sessions (40 days * 2 + 19 days * 1 = 99) -> EXPLORATORY
    for d in range(59):
        slots = (0, 5) if d < 40 else (0,)
        for slot in slots:
            c = candles[d * 16 + slot]
            record_idempotent_shadow_decision(
                db,
                instrument="CRUDEOIL",
                timeframe="15m",
                security_id="576264",
                regime="TRENDING_UP",
                direction="BUY",
                entry_price=c.close,
                feature_cutoff_at=c.timestamp,
                horizon_bars=4,
            )
    reconcile_shadow_outcomes(db, candles, horizon_bars=4)
    rd_59 = shadow_readiness_summary(db)
    assert rd_59["distinct_sessions_ist"] == 59
    assert rd_59["non_overlapping_outcomes"] == 99
    assert rd_59["readiness_status"] == "EXPLORATORY"

    # Add 1 more non-overlapping outcome on day 60 -> 60 sessions and 100 outcomes -> EVALUATION_ELIGIBLE
    c60 = candles[59 * 16]
    record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="TRENDING_UP",
        direction="BUY",
        entry_price=c60.close,
        feature_cutoff_at=c60.timestamp,
        horizon_bars=4,
    )
    reconcile_shadow_outcomes(db, candles, horizon_bars=4)
    rd_60 = shadow_readiness_summary(db)
    assert rd_60["distinct_sessions_ist"] == 60
    assert rd_60["non_overlapping_outcomes"] == 100
    assert rd_60["readiness_status"] == "EVALUATION_ELIGIBLE"
