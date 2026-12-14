"""Shared schema primitives: base model, provenance, envelopes."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from packages.common import timeutil
from packages.schemas.enums import DataMode, DataStatus, SCHEMA_VERSION

T = TypeVar("T")


class StrictModel(BaseModel):
    """Base for every cross-module contract.

    ``extra="forbid"`` means a payload that carries unexpected fields is
    rejected rather than silently accepted -- this is what makes LLM output and
    upstream responses safe to consume.
    """

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        use_enum_values=False,
        str_strip_whitespace=True,
        populate_by_name=True,
    )


class Provenance(StrictModel):
    """Where a record came from and whether it is authentic market data.

    The platform must never present simulated data as real. Every consumer that
    can influence a decision reads this object.
    """

    data_mode: DataMode
    provider: str | None = None
    source_system: str = "mcx.stillworks.in"
    source_endpoint: str | None = None
    is_authentic_market_data: bool = False
    captured_at: datetime | None = None
    fixture_id: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _authenticity_must_match_mode(self) -> Provenance:
        from packages.schemas.enums import AUTHENTIC_DATA_MODES

        expected = self.data_mode in AUTHENTIC_DATA_MODES
        if self.is_authentic_market_data and not expected:
            raise ValueError(
                f"data_mode={self.data_mode} cannot be flagged authentic market data"
            )
        return self

    @classmethod
    def live(cls, *, provider: str | None, endpoint: str | None = None) -> Provenance:
        return cls(
            data_mode=DataMode.LIVE_UPSTREAM,
            provider=provider,
            source_endpoint=endpoint,
            is_authentic_market_data=True,
            captured_at=timeutil.now_utc(),
        )

    @classmethod
    def capture(cls, *, provider: str | None, endpoint: str | None = None) -> Provenance:
        return cls(
            data_mode=DataMode.LOCAL_CAPTURE,
            provider=provider,
            source_endpoint=endpoint,
            is_authentic_market_data=True,
            captured_at=timeutil.now_utc(),
            notes="locally captured from the live socket; coverage gaps possible",
        )

    @classmethod
    def fixture(cls, fixture_id: str) -> Provenance:
        return cls(
            data_mode=DataMode.RECORDED_FIXTURE,
            provider="fixture",
            source_endpoint="fixture://recorded",
            is_authentic_market_data=False,
            fixture_id=fixture_id,
            notes="replayed from a recorded/anonymised fixture bundle",
        )

    @classmethod
    def synthetic(cls, seed: int | None = None) -> Provenance:
        return cls(
            data_mode=DataMode.SYNTHETIC_DEMO,
            provider="synthetic",
            source_endpoint="synthetic://generator",
            is_authentic_market_data=False,
            notes=f"deterministic demo data (seed={seed}); NOT real market data",
        )


class MarketSnapshotRef(StrictModel):
    """Reference to the exact market state observed at a decision instant."""

    snapshot_id: str
    instrument_symbol: str
    canonical_symbol: str
    security_id: str
    expiry: str
    exchange_segment: str
    observed_at: datetime
    exchange_timestamp: datetime
    ltpt: float | None = None
    data_status: DataStatus
    is_authentic_market_data: bool
    provenance: Provenance
    snapshot_hash: str | None = None


class ErrorBody(StrictModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class Envelope(StrictModel, Generic[T]):
    """Standard API envelope. ``ok`` is explicit so the UI cannot misread state."""

    ok: bool = True
    data: T | None = None
    error: ErrorBody | None = None
    schema_version: str = SCHEMA_VERSION
    server_time_utc: datetime = Field(default_factory=timeutil.now_utc)
    server_time_ist: datetime = Field(default_factory=lambda: timeutil.to_ist(timeutil.now_utc()))

    @model_validator(mode="after")
    def _error_requires_not_ok(self) -> Envelope:
        if self.error is not None and self.ok:
            raise ValueError("envelope with error must have ok=false")
        return self


class Page(StrictModel, Generic[T]):
    items: list[T] = Field(default_factory=list)
    total: int = 0
    limit: int = 100
    offset: int = 0
