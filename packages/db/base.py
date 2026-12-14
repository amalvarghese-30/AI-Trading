"""Database foundation: engine/session management and portable column types."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, String, TypeDecorator, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import JSON

from packages.common.errors import ConfigError
from packages.common.logging import get_logger
from packages.common.settings import Settings

logger = get_logger(__name__)


class Base(DeclarativeBase):
    pass


class UTCDateTime(TypeDecorator):
    """Timezone-safe datetime column.

    Always stores UTC and always returns an aware UTC datetime, regardless of
    backend. SQLite silently drops tzinfo, so without this decorator a naive
    datetime could be interpreted as local time -- exactly the class of bug this
    platform must not have.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if not isinstance(value, datetime):
            raise TypeError("UTCDateTime requires a datetime value")
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("naive datetime rejected by UTCDateTime; store aware UTC")
        return value.astimezone(UTC)

    def process_result_value(self, value: Any, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if not isinstance(value, datetime):
            return value
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


#: Portable JSON column (SQLite TEXT-backed JSON, PostgreSQL JSONB-compatible).
JSONColumn = JSON


def _normalise_sqlite_url(url: str) -> str:
    return url


def create_db_engine(settings: Settings) -> Engine:
    url = settings.database_url
    if not url:
        raise ConfigError("DATABASE_URL is not configured")
    kwargs: dict[str, Any] = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        # Ensure the parent directory exists for file-backed SQLite.
        if ":///" in url and ":memory:" not in url:
            path = url.split(":///", 1)[1]
            parent = os.path.dirname(os.path.abspath(path))
            if parent:
                os.makedirs(parent, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    else:
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 10
        kwargs["pool_recycle"] = 1800
    engine = create_engine(_normalise_sqlite_url(url), **kwargs)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record):  # noqa: ANN001
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()

    return engine


class Database:
    """Owns the engine and session factory for one process."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.engine = create_db_engine(settings)
        self.session_factory = sessionmaker(
            bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False, future=True
        )

    def create_all(self) -> None:
        from packages.db import models  # noqa: F401  (register mappers)

        Base.metadata.create_all(self.engine)
        logger.info("db schema created", extra={"backend": self.engine.dialect.name})

    def dispose(self) -> None:
        self.engine.dispose()

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self.session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def health(self) -> dict[str, Any]:
        from sqlalchemy import text

        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return {"connected": True, "backend": self.engine.dialect.name}
        except Exception as exc:  # pragma: no cover - defensive
            return {"connected": False, "backend": self.engine.dialect.name, "error": str(exc)}


def compact_str(length: int = 64) -> String:
    return String(length)
