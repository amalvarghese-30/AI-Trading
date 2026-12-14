"""Shared pytest fixtures.

Every test runs against a throwaway SQLite database and a settings object with
safe defaults. No test may touch the network unless it is marked
``opt_in_external``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from packages.common.settings import Settings
from packages.db.base import Database


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    db_path = tmp_path / "test.db"
    return Settings(
        _env_file=None,
        app_env="test",
        trading_mode="PAPER",
        live_trading_enabled=False,
        market_data_mode="fixture",
        database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        mcx_internal_api_key=None,
        llm_enabled=False,
        session_secret=None,
        tick_recorder_enabled=False,
        capture_dir=str(tmp_path / "captures"),
        fixture_dir=str(Path(__file__).resolve().parent / "fixtures" / "mcx"),
        paper_starting_cash_inr=500_000.0,
    )


@pytest.fixture()
def database(test_settings: Settings) -> Iterator[Database]:
    database = Database(test_settings)
    database.create_all()
    try:
        yield database
    finally:
        database.dispose()


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never let a developer's real credentials leak into a test run."""

    for name in (
        "MCX_INTERNAL_API_KEY",
        "DASHBOARD_PIN",
        "SESSION_SECRET",
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "DATABASE_URL",
        "REDIS_URL",
        "DHAN_CLIENT_ID",
        "DHAN_ACCESS_TOKEN",
        "ANGEL_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    os.environ.setdefault("TZ", "UTC")


@pytest.fixture()
def fixed_now():
    from packages.common import timeutil

    return timeutil.now_utc()
