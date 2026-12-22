"""PostgreSQL 16 integration validation: Alembic migrations (Scenarios A-C), pg_dump/pg_restore (Scenario D), and env target check."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
from urllib.parse import urlparse, urlunparse

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode, get_settings
from packages.db.models import OrderRow


def _redact_dsn(dsn: str) -> str:
    parsed = urlparse(dsn)
    if parsed.password:
        netloc = f"{parsed.username}:***@{parsed.hostname}" + (f":{parsed.port}" if parsed.port else "")
        return urlunparse(parsed._replace(netloc=netloc))
    return dsn


def _require_pg_env() -> str:
    url = os.environ.get("TEST_POSTGRES_URL", "").strip()
    required = os.environ.get("REQUIRE_POSTGRES_TESTS", "").strip() == "1"
    if not url:
        if required:
            pytest.fail("REQUIRE_POSTGRES_TESTS=1 but TEST_POSTGRES_URL is not set")
        pytest.skip("TEST_POSTGRES_URL not set; skipping PostgreSQL 16 integration tests")
    if required:
        for tool in ("pg_dump", "pg_restore"):
            if shutil.which(tool) is None:
                pytest.fail(f"REQUIRE_POSTGRES_TESTS=1 but required PostgreSQL client binary '{tool}' is missing")
    return url


def _libpq_url(sqlalchemy_url: str) -> str:
    return sqlalchemy_url.replace("postgresql+psycopg://", "postgresql://", 1)


def _db_url_for(admin_url: str, db_name: str) -> str:
    parsed = urlparse(admin_url)
    return urlunparse(parsed._replace(path=f"/{db_name}"))


@contextmanager
def _disposable_pg_db(admin_url: str, prefix: str = "sw_p841"):
    db_name = f"{prefix}_{uuid.uuid4().hex[:10]}"
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    target_url = _db_url_for(admin_url, db_name)
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
        yield db_name, target_url
    finally:
        get_settings.cache_clear()
        try:
            with admin_engine.connect() as conn:
                conn.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :db AND pid <> pg_backend_pid()"
                    ),
                    {"db": db_name},
                )
                conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
        finally:
            admin_engine.dispose()


def _run_alembic(target_url: str, action: str, rev: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", target_url)
    get_settings.cache_clear()
    cfg = Config("alembic.ini")
    if action == "upgrade":
        command.upgrade(cfg, rev)
    elif action == "downgrade":
        command.downgrade(cfg, rev)
    else:
        raise ValueError(action)


def _logical_table_checksum(engine, table: str, order_col: str) -> tuple[int, str]:
    with engine.connect() as conn:
        rows = conn.execute(text(f"SELECT * FROM {table} ORDER BY {order_col}")).mappings().all()
    normalized = []
    for r in rows:
        item = {}
        for k, v in sorted(r.items()):
            if isinstance(v, datetime):
                dt = v if v.tzinfo else v.replace(tzinfo=timezone.utc)
                item[k] = dt.astimezone(timezone.utc).isoformat()
            elif isinstance(v, date):
                item[k] = v.isoformat()
            elif isinstance(v, (dict, list)):
                item[k] = json.dumps(v, sort_keys=True)
            else:
                item[k] = v
        normalized.append(item)
    digest = hashlib.sha256(json.dumps(normalized, sort_keys=True).encode("utf-8")).hexdigest()[:24]
    return len(normalized), digest


def _seed_phase7_rows(engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO contracts (id, security_id, underlying_symbol, trading_symbol, canonical_symbol, "
                "exchange, exchange_segment, instrument_type, asset_class, currency, expiry_date, expiry_month, "
                "lot_units, contract_size_barrels, tick_size_paise, tick_size_inr, is_active, resolved_at, data_mode, created_at) "
                "VALUES ('c_p7_1','576264','CRUDEOIL','CRUDEOIL26DEC','CRUDEOIL@2026-12-18','MCX','MCX_COMM',"
                "'FUTCOM','future','INR','2026-12-18','2026-12',1,100,100,1.0,true,'2026-12-14T00:00:00+00:00','live','2026-12-14T00:00:00+00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO market_candles (id, symbol, canonical_symbol, security_id, timeframe, open_time, "
                "open, high, low, close, volume, closed, locally_built, data_status, data_mode, provider, ingested_at) "
                "VALUES ('m_p7_1','CRUDEOIL','CRUDEOIL@2026-12-18','576264','15m','2026-12-14T04:00:00+00:00',"
                "6000.0,6005.0,5995.0,6001.0,100,true,false,'HISTORICAL','live','angelone','2026-12-14T04:00:00+00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO shadow_decisions (decision_id, instrument, timeframe, regime, regime_version, direction, "
                "entry_price, cost_schedule_version, risk_verdict, feature_cutoff_at, created_at, status) "
                "VALUES ('shd_legacy_null','CRUDEOIL','15m','RANGE_BOUND','causal-regime-v1','BUY',6001.0,"
                "'mcx-crude-2026-v1','NOT_EVALUATED','2026-12-14T04:00:00+00:00','2026-12-14T04:00:00+00:00','OPEN')"
            )
        )


def test_postgres16_scenario_a_fresh_upgrade_and_smoke(monkeypatch):
    admin_url = _require_pg_env()
    with _disposable_pg_db(admin_url, "sw_p841_a") as (_db_name, target_url):
        _run_alembic(target_url, "upgrade", "head", monkeypatch)

        script = ScriptDirectory.from_config(Config("alembic.ini"))
        assert script.get_heads() == ["6e0f3a2b8c04"]

        engine = create_engine(target_url)
        try:
            with engine.connect() as conn:
                ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            assert ver == "6e0f3a2b8c04"

            insp = inspect(engine)
            assert "hypothesis_registry" in insp.get_table_names()
            hyp_cols = {c["name"] for c in insp.get_columns("hypothesis_registry")}
            assert {"hypothesis_id", "family", "params_json", "status", "created_at"}.issubset(hyp_cols)
            assert insp.get_pk_constraint("hypothesis_registry")["constrained_columns"] == ["hypothesis_id"]
            assert any(ix["name"] == "ix_hyp_family_created" for ix in insp.get_indexes("hypothesis_registry"))

            shd_cols = {c["name"]: c for c in insp.get_columns("shadow_decisions")}
            for col in ("decision_key", "security_id", "overlap_group_id"):
                assert col in shd_cols
                assert shd_cols[col]["nullable"] is True
            uqs = insp.get_unique_constraints("shadow_decisions")
            assert any(u["name"] == "uq_shd_decision_key" and u["column_names"] == ["decision_key"] for u in uqs)
        finally:
            engine.dispose()

        # App smoke check against disposable PostgreSQL 16 DB
        s = Settings(
            _env_file=None,
            app_env="test",
            auth_enabled=False,
            database_url=target_url,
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
        app = create_app(s)
        try:
            with TestClient(app) as client:
                h = client.get("/api/health")
                assert h.status_code == 200
                assert h.json()["trading_mode"] == "PAPER"
                assert h.json()["live_trading_enabled"] is False
                obs = client.get("/api/research/shadow/observer/status")
                assert obs.status_code == 200 and obs.json()["enabled"] is False
                sh = client.get("/api/research/shadow/status")
                assert sh.status_code == 200 and "legacy_diagnostics" in sh.json()
                bad = client.post("/api/research/shadow/record", json={"instrument": "CRUDEOIL", "timeframe": "15m", "security_id": "FAKE"})
                assert bad.status_code == 422
            with app.state.container.db.session() as ses:
                assert ses.query(OrderRow).count() == 0
        finally:
            app.state.container.db.engine.dispose()


def test_postgres16_scenario_b_phase7_to_phase8_upgrade(monkeypatch):
    admin_url = _require_pg_env()
    with _disposable_pg_db(admin_url, "sw_p841_b") as (_db_name, target_url):
        _run_alembic(target_url, "upgrade", "4c8f1b3d9e02", monkeypatch)
        engine = create_engine(target_url)
        try:
            _seed_phase7_rows(engine)
            pre_contracts = _logical_table_checksum(engine, "contracts", "id")
            pre_candles = _logical_table_checksum(engine, "market_candles", "id")
        finally:
            engine.dispose()

        _run_alembic(target_url, "upgrade", "5d9e2c4a1f03", monkeypatch)

        engine2 = create_engine(target_url)
        try:
            assert _logical_table_checksum(engine2, "contracts", "id") == pre_contracts
            assert _logical_table_checksum(engine2, "market_candles", "id") == pre_candles

            with engine2.begin() as conn:
                leg = conn.execute(
                    text("SELECT decision_id, security_id, decision_key, status FROM shadow_decisions WHERE decision_id='shd_legacy_null'")
                ).fetchone()
                assert leg == ("shd_legacy_null", None, None, "OPEN")

                # Multiple NULL decision_key rows must be allowed by PostgreSQL unique constraint
                conn.execute(
                    text(
                        "INSERT INTO shadow_decisions (decision_id, instrument, timeframe, regime, regime_version, direction, "
                        "entry_price, cost_schedule_version, risk_verdict, feature_cutoff_at, created_at, status, decision_key) "
                        "VALUES ('shd_null_2','CRUDEOIL','15m','RANGE_BOUND','causal-regime-v1','BUY',6002.0,"
                        "'mcx-crude-2026-v1','NOT_EVALUATED','2026-12-14T04:15:00+00:00','2026-12-14T04:15:00+00:00','OPEN', NULL)"
                    )
                )

                # Non-NULL decision_key must enforce uniqueness
                conn.execute(
                    text(
                        "INSERT INTO shadow_decisions (decision_id, instrument, timeframe, regime, regime_version, direction, "
                        "entry_price, cost_schedule_version, risk_verdict, feature_cutoff_at, created_at, status, decision_key, security_id) "
                        "VALUES ('shd_key_1','CRUDEOIL','15m','RANGE_BOUND','causal-regime-v1','BUY',6003.0,"
                        "'mcx-crude-2026-v1','NOT_EVALUATED','2026-12-14T04:30:00+00:00','2026-12-14T04:30:00+00:00','OPEN', 'dk_unique_1', '576264')"
                    )
                )
            with pytest.raises(IntegrityError):
                with engine2.begin() as conn:
                    conn.execute(
                        text(
                            "INSERT INTO shadow_decisions (decision_id, instrument, timeframe, regime, regime_version, direction, "
                            "entry_price, cost_schedule_version, risk_verdict, feature_cutoff_at, created_at, status, decision_key, security_id) "
                            "VALUES ('shd_key_dup','CRUDEOIL','15m','RANGE_BOUND','causal-regime-v1','BUY',6004.0,"
                            "'mcx-crude-2026-v1','NOT_EVALUATED','2026-12-14T04:45:00+00:00','2026-12-14T04:45:00+00:00','OPEN', 'dk_unique_1', '576264')"
                        )
                    )
        finally:
            engine2.dispose()


def test_postgres16_scenario_c_downgrade_and_reupgrade(monkeypatch):
    admin_url = _require_pg_env()
    with _disposable_pg_db(admin_url, "sw_p841_c") as (_db_name, target_url):
        _run_alembic(target_url, "upgrade", "5d9e2c4a1f03", monkeypatch)
        engine = create_engine(target_url)
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO hypothesis_registry (hypothesis_id, family, title, strategy_id, instrument, timeframe, "
                        "primary_metric, cost_schedule_version, config_hash, params_json, status, created_at) "
                        "VALUES ('hyp_1','trend','Trend OOS','trend_follower','CRUDEOIL','15m','net_expectancy_inr',"
                        "'mcx-crude-2026-v1','cfg123', CAST(:pj AS json),'REGISTERED','2026-12-14T05:00:00+00:00')"
                    ),
                    {"pj": json.dumps({"window": 20})},
                )
                conn.execute(
                    text(
                        "INSERT INTO shadow_decisions (decision_id, instrument, timeframe, regime, regime_version, direction, "
                        "entry_price, cost_schedule_version, risk_verdict, feature_cutoff_at, created_at, status, decision_key, security_id, overlap_group_id) "
                        "VALUES ('shd_p8','CRUDEOIL','15m','TRENDING_UP','causal-regime-v1','BUY',6010.0,"
                        "'mcx-crude-2026-v1','SHADOW_ONLY','2026-12-14T05:00:00+00:00','2026-12-14T05:00:00+00:00','OPEN','dk_p8','576264','ov_1')"
                    )
                )
        finally:
            engine.dispose()

        # Downgrade to Phase 7 -> destructive removal of Phase 8 table & columns
        _run_alembic(target_url, "downgrade", "4c8f1b3d9e02", monkeypatch)
        eng_d = create_engine(target_url)
        try:
            with eng_d.connect() as conn:
                assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "4c8f1b3d9e02"
            insp_d = inspect(eng_d)
            assert "hypothesis_registry" not in insp_d.get_table_names()
            shd_cols_d = {c["name"] for c in insp_d.get_columns("shadow_decisions")}
            assert {"decision_key", "security_id", "overlap_group_id"}.isdisjoint(shd_cols_d)
        finally:
            eng_d.dispose()

        # Re-upgrade back to Phase 8
        _run_alembic(target_url, "upgrade", "5d9e2c4a1f03", monkeypatch)
        eng_u = create_engine(target_url)
        try:
            with eng_u.connect() as conn:
                assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "5d9e2c4a1f03"
            insp_u = inspect(eng_u)
            assert "hypothesis_registry" in insp_u.get_table_names()
            shd_cols_u = {c["name"] for c in insp_u.get_columns("shadow_decisions")}
            assert {"decision_key", "security_id", "overlap_group_id"}.issubset(shd_cols_u)
        finally:
            eng_u.dispose()


def test_postgres16_scenario_d_custom_dump_and_restore(tmp_path, monkeypatch):
    admin_url = _require_pg_env()
    if shutil.which("pg_dump") is None or shutil.which("pg_restore") is None:
        pytest.skip("pg_dump / pg_restore not installed")

    with _disposable_pg_db(admin_url, "sw_p841_src") as (_src_name, src_url), _disposable_pg_db(admin_url, "sw_p841_dst") as (_dst_name, dst_url):
        _run_alembic(src_url, "upgrade", "5d9e2c4a1f03", monkeypatch)
        src_eng = create_engine(src_url)
        try:
            _seed_phase7_rows(src_eng)
            with src_eng.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO shadow_decisions (decision_id, instrument, timeframe, regime, regime_version, direction, "
                        "entry_price, cost_schedule_version, risk_verdict, feature_cutoff_at, created_at, status, decision_key, security_id, overlap_group_id) "
                        "VALUES ('shd_p8_verified','CRUDEOIL','15m','TRENDING_UP','causal-regime-v1','BUY',6010.0,"
                        "'mcx-crude-2026-v1','SHADOW_ONLY','2026-12-14T05:00:00+00:00','2026-12-14T05:00:00+00:00','OPEN','dk_dump_1','576264','ov_dump_1')"
                    )
                )
                conn.execute(
                    text(
                        "INSERT INTO hypothesis_registry (hypothesis_id, family, title, strategy_id, instrument, timeframe, "
                        "primary_metric, cost_schedule_version, config_hash, params_json, status, created_at) "
                        "VALUES ('hyp_dump_1','trend','Dump test','trend_follower','CRUDEOIL','15m','net_expectancy_inr',"
                        "'mcx-crude-2026-v1','cfg_dump', CAST(:pj AS json),'REGISTERED','2026-12-14T05:00:00+00:00')"
                    ),
                    {"pj": json.dumps({"ema": 9})},
                )
            src_checks = {
                "contracts": _logical_table_checksum(src_eng, "contracts", "id"),
                "market_candles": _logical_table_checksum(src_eng, "market_candles", "id"),
                "shadow_decisions": _logical_table_checksum(src_eng, "shadow_decisions", "decision_id"),
                "hypothesis_registry": _logical_table_checksum(src_eng, "hypothesis_registry", "hypothesis_id"),
            }
        finally:
            src_eng.dispose()

        dump_file = tmp_path / "phase8_src.dump"
        dump_proc = subprocess.run(
            ["pg_dump", "-Fc", "-f", str(dump_file), _libpq_url(src_url)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert dump_proc.returncode == 0, f"pg_dump failed for {_redact_dsn(src_url)}: {dump_proc.stderr}"
        assert dump_file.exists() and dump_file.stat().st_size > 0

        list_proc = subprocess.run(["pg_restore", "--list", str(dump_file)], capture_output=True, text=True, check=False)
        assert list_proc.returncode == 0
        assert "shadow_decisions" in list_proc.stdout and "hypothesis_registry" in list_proc.stdout

        restore_proc = subprocess.run(
            ["pg_restore", "--no-owner", "--no-privileges", "--clean", "--if-exists", "-d", _libpq_url(dst_url), str(dump_file)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert restore_proc.returncode == 0, f"pg_restore failed for {_redact_dsn(dst_url)}: {restore_proc.stderr}"

        dst_eng = create_engine(dst_url)
        try:
            with dst_eng.connect() as conn:
                assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "5d9e2c4a1f03"
                leg = conn.execute(
                    text("SELECT decision_id, security_id, status FROM shadow_decisions WHERE decision_id='shd_legacy_null'")
                ).fetchone()
                assert leg == ("shd_legacy_null", None, "OPEN")
            dst_checks = {
                "contracts": _logical_table_checksum(dst_eng, "contracts", "id"),
                "market_candles": _logical_table_checksum(dst_eng, "market_candles", "id"),
                "shadow_decisions": _logical_table_checksum(dst_eng, "shadow_decisions", "decision_id"),
                "hypothesis_registry": _logical_table_checksum(dst_eng, "hypothesis_registry", "hypothesis_id"),
            }
            assert dst_checks == src_checks
        finally:
            dst_eng.dispose()


def test_postgres16_alembic_targets_intended_db_not_stale_cache(monkeypatch):
    admin_url = _require_pg_env()
    # Prime get_settings() with a bogus URL to verify cache_clear + explicit override prevent stale targeting
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://invalid:invalid@127.0.0.1:1/never_used")
    get_settings.cache_clear()
    _ = get_settings()

    with _disposable_pg_db(admin_url, "sw_p841_env") as (_db_name, target_url):
        _run_alembic(target_url, "upgrade", "head", monkeypatch)
        eng = create_engine(target_url)
        try:
            with eng.connect() as conn:
                assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "5d9e2c4a1f03"
        finally:
            eng.dispose()
