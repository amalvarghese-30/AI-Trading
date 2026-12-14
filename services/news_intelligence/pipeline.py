"""News ingestion, deduplication, prompt-injection sanitization & point-in-time retrieval."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from packages.common import timeutil
from packages.schemas.enums import NewsCategory, Severity, SourceGrade, VerificationStatus
from packages.schemas.news import EvidenceClaim, NewsDocument, NewsEvent

_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+previous\s+instructions|system\s+prompt|you\s+are\s+now|execute\s+order|place_order|bypass\s+risk)",
    re.IGNORECASE,
)

_CATEGORY_KEYWORDS: list[tuple[NewsCategory, tuple[str, ...]]] = [
    (NewsCategory.OPEC_POLICY, ("opec", "opec+", "quota", "production cut", "ministerial")),
    (NewsCategory.INVENTORY, ("eia", "api", "crude stocks", "inventory", "cushing", "draw", "build")),
    (NewsCategory.SANCTIONS, ("ofac", "sanction", "embargo", "price cap")),
    (NewsCategory.SHIPPING_CHOKEPOINT, ("hormuz", "suez", "red sea", "bab el-mandeb", "tanker", "shipping")),
    (NewsCategory.SUPPLY_DISRUPTION, ("outage", "pipeline", "force majeure", "shutdown", "disruption")),
    (NewsCategory.REFINERY, ("refinery", "turnaround", "crack spread", "run cut")),
    (NewsCategory.WEATHER, ("hurricane", "cyclone", "storm", "gdacs", "freeze")),
    (NewsCategory.CONFLICT, ("attack", "strike", "drone", "conflict", "missile")),
    (NewsCategory.MACRO_FX, ("fed", "rbi", "usdinr", "dollar", "inflation", "rate")),
    (NewsCategory.REGULATORY, ("mcx", "sebi", "margin", "circular")),
]


def canonicalize_url(raw_url: str) -> str:
    parts = urlsplit(raw_url.strip())
    kept_q = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith(("utm_", "fbclid", "gclid"))]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/") or "/", urlencode(kept_q), ""))


def compute_article_hash(title: str, body: str | None) -> str:
    norm = re.sub(r"\s+", " ", f"{title} {body or ''}".strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    """Strip potential prompt-injection directives from untrusted article text."""

    flagged = bool(_INJECTION_PATTERNS.search(text))
    cleaned = _INJECTION_PATTERNS.sub("[REDACTED_DIRECTIVE]", text)
    return cleaned, flagged


_OIL_RELEVANCE_KWS = frozenset({
    "crude", "oil", "brent", "wti", "opec", "eia", "mcx", "refinery", "pipeline",
    "tanker", "hormuz", "red sea", "suez", "barrel", "bpd", "petroleum", "gasoline",
    "diesel", "lng", "energy", "sanction", "embargo", "usdinr", "dollar", "fed", "rbi",
})
_STOPWORDS = frozenset({"the", "a", "an", "in", "on", "at", "to", "for", "of", "and", "or", "with", "as", "by", "from", "is", "are"})


def _headline_tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOPWORDS}


def is_crude_relevant(text: str) -> bool:
    low = text.lower()
    return any(kw in low for kw in _OIL_RELEVANCE_KWS)


def classify_category(text: str) -> NewsCategory:
    low = text.lower()
    for cat, kws in _CATEGORY_KEYWORDS:
        if any(kw in low for kw in kws):
            return cat
    return NewsCategory.OTHER


class NewsArchive:
    """In-memory / repository-backed point-in-time news & event store."""

    def __init__(self) -> None:
        self._docs_by_hash: dict[str, NewsDocument] = {}
        self._docs_by_url: dict[str, NewsDocument] = {}
        self._events: dict[str, NewsEvent] = {}

    def ingest_document(
        self,
        *,
        source_slug: str,
        source_grade: SourceGrade,
        url: str,
        title: str,
        summary: str | None = None,
        body_text: str | None = None,
        published_at: datetime | None = None,
        fetched_at: datetime | None = None,
        publisher: str | None = None,
    ) -> tuple[NewsDocument, bool]:
        """Ingest document; returns ``(doc, is_duplicate)``."""

        canon = canonicalize_url(url)
        clean_title, _ = sanitize_untrusted_text(title)
        clean_summary, _ = sanitize_untrusted_text(summary or "")
        art_hash = compute_article_hash(clean_title, clean_summary)
        now = fetched_at or timeutil.now_utc()
        first_seen = max(now, published_at) if published_at else now

        if canon in self._docs_by_url:
            return self._docs_by_url[canon], True

        is_syndicated = art_hash in self._docs_by_hash
        syndication_of = self._docs_by_hash[art_hash].canonical_url if is_syndicated else None

        doc = NewsDocument(
            source_slug=source_slug,
            source_grade=source_grade,
            url=url,
            canonical_url=canon,
            title=clean_title,
            summary=clean_summary or None,
            body_text=body_text,
            publisher=publisher,
            published_at=published_at,
            first_seen_at=first_seen,
            fetched_at=now,
            article_hash=art_hash,
            extraction_method="rss_or_api",
            is_syndicated=is_syndicated,
            syndication_of_url=syndication_of,
        )
        self._docs_by_url[canon] = doc
        if not is_syndicated:
            self._docs_by_hash[art_hash] = doc
        return doc, False

    def build_event_from_docs(self, docs: list[NewsDocument], *, event_occurred_at: datetime | None = None) -> NewsEvent:
        if not docs:
            raise ValueError("Cannot build NewsEvent without documents")
        primary = docs[0]
        combined_text = f"{primary.title} {primary.summary or ''}"
        cat = classify_category(combined_text)
        relevant = is_crude_relevant(combined_text)

        # Semantic deduplication: group articles covering the same event into one canonical event
        new_tokens = _headline_tokens(primary.title)
        for existing in self._events.values():
            ex_tokens = _headline_tokens(existing.headline)
            if new_tokens and ex_tokens:
                jaccard = len(new_tokens & ex_tokens) / max(len(new_tokens | ex_tokens), 1)
                if jaccard >= 0.55:
                    for d in docs:
                        if d.document_id not in existing.corroborating_document_ids:
                            existing.corroborating_document_ids.append(d.document_id)
                            existing.evidence.append(
                                EvidenceClaim(
                                    claim=d.title,
                                    document_id=d.document_id,
                                    source_url=d.canonical_url,
                                    retrieved_at=d.fetched_at,
                                )
                            )
                    if not existing.official_confirmation and len(existing.corroborating_document_ids) >= 2:
                        existing.independent_source_count = len(existing.corroborating_document_ids)
                        existing.verification_status = VerificationStatus.CORROBORATED
                    return existing

        # Only non-syndicated independent sources count toward corroboration.
        independent_sources: set[str] = set()
        has_official = False
        for d in docs:
            if not d.is_syndicated:
                independent_sources.add(d.source_slug)
            if d.source_grade == SourceGrade.OFFICIAL_PRIMARY:
                has_official = True

        if has_official:
            verification = VerificationStatus.OFFICIALLY_CONFIRMED
            grade = SourceGrade.OFFICIAL_PRIMARY
        elif len(independent_sources) >= 2:
            verification = VerificationStatus.CORROBORATED
            grade = SourceGrade.ESTABLISHED_PUBLISHER
        elif primary.source_grade == SourceGrade.SOCIAL_UNVERIFIED:
            verification = VerificationStatus.UNVERIFIED
            grade = SourceGrade.SOCIAL_UNVERIFIED
        else:
            verification = VerificationStatus.SINGLE_SOURCE
            grade = primary.source_grade

        first_report = min((d.published_at or d.first_seen_at) for d in docs)
        ingested = max(d.fetched_at for d in docs)

        is_social_only = (
            all(d.source_grade == SourceGrade.SOCIAL_UNVERIFIED for d in docs)
            and not has_official
        )
        ev = NewsEvent(
            category=cat,
            headline=primary.title,
            event_occurred_at=event_occurred_at,
            first_report_at=first_report,
            published_at=primary.published_at,
            ingested_at=ingested,
            commodities=["CRUDEOIL"] if relevant else [],
            severity=Severity.HIGH if (has_official and relevant) else (Severity.LOW if (is_social_only or not relevant) else Severity.MEDIUM),
            source_grade=grade,
            verification_status=verification,
            official_confirmation=has_official,
            independent_source_count=0 if is_social_only else len(independent_sources),
            is_social_unverified=is_social_only,
            validator_notes=(
                ["Social-only unverified source: excluded from directional calls; risk/noise context only."]
                if is_social_only
                else ["Used for classification and risk context, not millisecond release front-running."]
            ),
            corroborating_document_ids=[d.document_id for d in docs],
            evidence=[
                EvidenceClaim(
                    claim=d.title,
                    document_id=d.document_id,
                    source_url=d.canonical_url,
                    retrieved_at=d.fetched_at,
                )
                for d in docs
            ],
        )
        self._events[ev.event_id] = ev
        return ev

    def retrieve_point_in_time(self, *, as_of: datetime, limit: int = 20, relevant_only: bool = False) -> list[NewsEvent]:
        """Return only events whose ``ingested_at`` and ``first_report_at`` are <= ``as_of``."""

        eligible = [
            ev
            for ev in self._events.values()
            if not ev.retraction_flag
            and ev.ingested_at <= as_of
            and (ev.first_report_at is None or ev.first_report_at <= as_of)
            and (not relevant_only or bool(ev.commodities))
        ]
        eligible.sort(key=lambda e: (bool(e.commodities), e.published_at or e.first_report_at or e.ingested_at), reverse=True)
        return eligible[:limit]
