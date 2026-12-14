"""News and event-intelligence contracts (prompt section 8).

Key invariants encoded here:

* An article is not an event: many documents can support one event.
* Publication time, event-occurred time, first-seen time and ingestion time are
  separate fields; hindsight leakage is caught by comparing them.
* Corroboration counts *independent* sources; syndicated copies do not count.
* There is no invented numeric "truth score". Severity/confidence are explicit
  editorial judgements with a rationale.
"""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import Field, model_validator

from packages.common import timeutil
from packages.common.ids import new_id
from packages.schemas.common import StrictModel
from packages.schemas.enums import (
    NewsCategory,
    Severity,
    SourceGrade,
    VerificationStatus,
)


class NewsSource(StrictModel):
    source_id: str
    slug: str
    name: str
    source_grade: SourceGrade
    homepage_url: str | None = None
    feed_url: str | None = None
    access_method: str
    licence_note: str
    terms_url: str | None = None
    enabled: bool = False
    requires_credentials: bool = False
    quota_note: str | None = None
    retain_content: bool = False
    notes: str | None = None


class SourceHealth(StrictModel):
    source_slug: str
    status: str
    last_success_at: datetime | None = None
    last_error_at: datetime | None = None
    last_error: str | None = None
    consecutive_failures: int = 0
    documents_last_24h: int = 0
    checked_at: datetime = Field(default_factory=timeutil.now_utc)


class NewsDocument(StrictModel):
    document_id: str = Field(default_factory=lambda: new_id("doc"))
    source_slug: str
    source_grade: SourceGrade
    url: str
    canonical_url: str
    title: str
    summary: str | None = None
    body_text: str | None = None
    language: str | None = None
    author: str | None = None
    publisher: str | None = None

    published_at: datetime | None = None
    updated_at: datetime | None = None
    first_seen_at: datetime = Field(default_factory=timeutil.now_utc)
    fetched_at: datetime = Field(default_factory=timeutil.now_utc)

    article_hash: str
    extraction_method: str
    rights_metadata: dict = Field(default_factory=dict)
    is_syndicated: bool = False
    syndication_of_url: str | None = None
    raw_payload_ref: str | None = None

    @model_validator(mode="after")
    def _times_aware(self) -> NewsDocument:
        for label in ("published_at", "updated_at", "first_seen_at", "fetched_at"):
            value = getattr(self, label)
            if value is not None and value.tzinfo is None:
                raise ValueError(f"{label} must be timezone-aware")
        if self.published_at and self.first_seen_at < self.published_at:
            # Feeding a first_seen_at earlier than publication would let the
            # pipeline "know" about an article before it existed -- a leakage bug.
            raise ValueError("first_seen_at cannot precede published_at")
        return self

    def is_backdated(self) -> bool:
        return bool(
            self.published_at and self.first_seen_at - self.published_at > _one_day()
        )


def _one_day():
    from datetime import timedelta

    return timedelta(days=1)


class EvidenceClaim(StrictModel):
    claim: str
    document_id: str
    source_url: str
    quote: str | None = None
    retrieved_at: datetime = Field(default_factory=timeutil.now_utc)


class NewsEvent(StrictModel):
    event_id: str = Field(default_factory=lambda: new_id("evt"))
    category: NewsCategory
    headline: str

    event_occurred_at: datetime | None = None
    first_report_at: datetime | None = None
    published_at: datetime | None = None
    updated_at: datetime | None = None
    ingested_at: datetime = Field(default_factory=timeutil.now_utc)

    regions: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)
    commodities: list[str] = Field(default_factory=lambda: ["CRUDEOIL"])
    affected_instruments: list[str] = Field(default_factory=list)

    severity: Severity | None = None
    severity_rationale: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_rationale: str | None = None

    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    source_grade: SourceGrade | None = None

    expected_direction: str | None = None
    expected_horizon: str | None = None
    expected_direction_is_hypothesis: bool = True

    corroborating_document_ids: list[str] = Field(default_factory=list)
    contradicting_document_ids: list[str] = Field(default_factory=list)
    independent_source_count: int = 0
    official_confirmation: bool = False
    correction_flag: bool = False
    retraction_flag: bool = False

    evidence: list[EvidenceClaim] = Field(default_factory=list)
    extraction_model: str | None = None
    extraction_prompt_version: str | None = None
    deterministic_validators_passed: bool = False
    validator_notes: list[str] = Field(default_factory=list)
    is_social_unverified: bool = False

    @model_validator(mode="after")
    def _verification_consistency(self) -> NewsEvent:
        if self.retraction_flag and self.verification_status is not VerificationStatus.RETRACTED:
            raise ValueError("retraction_flag requires verification_status=retracted")
        if self.verification_status is VerificationStatus.CORROBORATED and self.independent_source_count < 2:
            raise ValueError("corroborated events require >=2 independent sources")
        if self.verification_status is VerificationStatus.OFFICIALLY_CONFIRMED and not self.official_confirmation:
            raise ValueError("officially_confirmed requires official_confirmation=true")
        if self.is_social_unverified and self.verification_status is VerificationStatus.OFFICIALLY_CONFIRMED:
            raise ValueError("a social-only claim cannot be officially confirmed")
        return self

    def known_at(self, as_of: datetime) -> bool:
        """Point-in-time guard: was this event knowable at ``as_of``?"""

        reference = self.first_report_at or self.published_at or self.ingested_at
        return reference <= as_of


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EventStudyWindow(StrictModel):
    label: str
    minutes_after: int
    return_ticks: float | None = None
    return_pct: float | None = None
    sample_size: int = 0


class EventStudyResult(StrictModel):
    event_id: str
    event_category: NewsCategory
    event_time: datetime
    windows: list[EventStudyWindow] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    computed_at: datetime = Field(default_factory=timeutil.now_utc)
