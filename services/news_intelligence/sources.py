"""News source registry and SSRF-safe fetcher."""

from __future__ import annotations

import httpx

from packages.common.settings import Settings
from packages.schemas.enums import SourceGrade
from packages.schemas.news import NewsSource
from services.news_intelligence.url_safety import DEFAULT_POLICY, UrlSafetyPolicy, ensure_safe_url

DEFAULT_NEWS_SOURCES: tuple[NewsSource, ...] = (
    NewsSource(
        source_id="src_eia",
        slug="eia_petroleum",
        name="U.S. Energy Information Administration (EIA)",
        source_grade=SourceGrade.OFFICIAL_PRIMARY,
        homepage_url="https://www.eia.gov",
        feed_url="https://www.eia.gov/rss/todayinenergy.xml",
        access_method="rss",
        licence_note="U.S. Government public domain; attribute EIA.",
        enabled=True,
    ),
    NewsSource(
        source_id="src_eia_press",
        slug="eia_press",
        name="U.S. EIA Press Releases",
        source_grade=SourceGrade.OFFICIAL_PRIMARY,
        homepage_url="https://www.eia.gov",
        feed_url="https://www.eia.gov/rss/press_rss.xml",
        access_method="rss",
        licence_note="U.S. Government public domain; attribute EIA.",
        enabled=True,
    ),
    NewsSource(
        source_id="src_oilprice",
        slug="oilprice_main",
        name="OilPrice.com Crude & Energy News",
        source_grade=SourceGrade.ESTABLISHED_PUBLISHER,
        homepage_url="https://oilprice.com",
        feed_url="https://oilprice.com/rss/main",
        access_method="rss",
        licence_note="Public RSS feed; link & attribute OilPrice.com.",
        enabled=True,
    ),
    NewsSource(
        source_id="src_rigzone",
        slug="rigzone_latest",
        name="Rigzone Oil & Gas Industry News",
        source_grade=SourceGrade.ESTABLISHED_PUBLISHER,
        homepage_url="https://www.rigzone.com",
        feed_url="https://www.rigzone.com/news/rss/rigzone_latest.aspx",
        access_method="rss",
        licence_note="Public RSS feed (anti-bot 202 on automated clients); opt-in.",
        enabled=False,
    ),
    NewsSource(
        source_id="src_cnbc_energy",
        slug="cnbc_energy",
        name="CNBC Energy & Commodities",
        source_grade=SourceGrade.ESTABLISHED_PUBLISHER,
        homepage_url="https://www.cnbc.com",
        feed_url="https://www.cnbc.com/id/19836768/device/rss/rss.html",
        access_method="rss",
        licence_note="Public RSS feed (HTTP 403 on non-browser clients); opt-in.",
        enabled=False,
    ),
    NewsSource(
        source_id="src_fxstreet",
        slug="fxstreet_macro",
        name="FXStreet Macro, USD & Central Banks",
        source_grade=SourceGrade.ESTABLISHED_PUBLISHER,
        homepage_url="https://www.fxstreet.com",
        feed_url="https://www.fxstreet.com/rss/news",
        access_method="rss",
        licence_note="Public RSS feed (HTTP 403 on non-browser clients); opt-in.",
        enabled=False,
    ),
    NewsSource(
        source_id="src_opec",
        slug="opec_press",
        name="OPEC Press Releases",
        source_grade=SourceGrade.OFFICIAL_PRIMARY,
        homepage_url="https://www.opec.org",
        feed_url="https://www.opec.org/opec_web/en/press_room/28.htm",
        access_method="rss_or_html",
        licence_note="Public OPEC press releases (HTTP 403 on automated clients); opt-in.",
        enabled=False,
    ),
    NewsSource(
        source_id="src_fed_press",
        slug="fed_press",
        name="Federal Reserve Press Releases",
        source_grade=SourceGrade.OFFICIAL_PRIMARY,
        homepage_url="https://www.federalreserve.gov",
        feed_url="https://www.federalreserve.gov/feeds/press_all.xml",
        access_method="rss",
        licence_note="U.S. Federal Reserve public domain RSS; attribute Federal Reserve.",
        enabled=True,
    ),
    NewsSource(
        source_id="src_rbi_press",
        slug="rbi_press",
        name="Reserve Bank of India (RBI) Press Releases",
        source_grade=SourceGrade.OFFICIAL_PRIMARY,
        homepage_url="https://www.rbi.org.in",
        feed_url="https://www.rbi.org.in/pressreleases_rss.xml",
        access_method="rss",
        licence_note="Official RBI public RSS; attribute Reserve Bank of India.",
        enabled=True,
    ),
    NewsSource(
        source_id="src_et_commodities",
        slug="et_commodities",
        name="Economic Times India Commodities",
        source_grade=SourceGrade.ESTABLISHED_PUBLISHER,
        homepage_url="https://economictimes.indiatimes.com",
        feed_url="https://economictimes.indiatimes.com/markets/commodities/rssfeeds/1808152121.cms",
        access_method="rss",
        licence_note="Public RSS feed; link & attribute Economic Times.",
        enabled=False,
    ),
    NewsSource(
        source_id="src_mcx",
        slug="mcx_circulars",
        name="MCX India Circulars & Notices",
        source_grade=SourceGrade.OFFICIAL_PRIMARY,
        homepage_url="https://www.mcxindia.com",
        feed_url="https://www.mcxindia.com/circulars/all-circulars",
        access_method="html",
        licence_note="Public exchange notices; attribute MCX.",
        enabled=True,
    ),
    NewsSource(
        source_id="src_open_meteo",
        slug="open_meteo",
        name="Open-Meteo Marine & Weather (Persian Gulf)",
        source_grade=SourceGrade.OFFICIAL_PRIMARY,
        homepage_url="https://open-meteo.com",
        feed_url="https://api.open-meteo.com/v1/forecast?latitude=29.3759&longitude=47.9774&current=temperature_2m,wind_speed_10m",
        access_method="json_api",
        licence_note="CC BY 4.0 open weather API.",
        enabled=True,
    ),
    NewsSource(
        source_id="src_gdacs",
        slug="gdacs_alerts",
        name="GDACS Global Disaster Alerts",
        source_grade=SourceGrade.OFFICIAL_PRIMARY,
        homepage_url="https://www.gdacs.org",
        feed_url="https://www.gdacs.org/xml/rss.xml",
        access_method="rss",
        licence_note="UN/EC public disaster alerts.",
        enabled=True,
    ),
    NewsSource(
        source_id="src_gdelt",
        slug="gdelt_events",
        name="GDELT Project Discovery",
        source_grade=SourceGrade.SECONDARY_REPORT,
        homepage_url="https://www.gdeltproject.org",
        feed_url="https://api.gdeltproject.org/api/v2/doc/doc",
        access_method="json_api",
        licence_note="Public event index; requires primary-source corroboration.",
        enabled=False,
    ),
)


def list_configured_sources(settings: Settings) -> list[NewsSource]:
    out: list[NewsSource] = []
    for src in DEFAULT_NEWS_SOURCES:
        flag = settings.news_source_flags.get(src.slug)
        enabled = src.enabled if flag is None else bool(flag)
        out.append(src.model_copy(update={"enabled": enabled}))
    return out


async def fetch_safe_feed(
    url: str,
    *,
    settings: Settings,
    policy: UrlSafetyPolicy = DEFAULT_POLICY,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Validate URL against SSRF policy and fetch without following redirects."""

    safe = ensure_safe_url(url, policy=policy)
    async with httpx.AsyncClient(
        timeout=settings.news_http_timeout_seconds,
        follow_redirects=False,
        transport=transport,
        headers={"User-Agent": settings.news_user_agent},
    ) as client:
        resp = await client.get(safe.url)
        if 300 <= resp.status_code < 400:
            raise ValueError(f"Redirects are forbidden for untrusted news feeds (HTTP {resp.status_code})")
        resp.raise_for_status()
        return resp.text


async def poll_official_feeds(
    settings: Settings,
    archive,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    """Poll enabled public feeds safely (RSS/Atom, HTML notices, JSON API) and ingest verified events."""

    import json as _json
    import re
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    from html import unescape
    from urllib.parse import urljoin
    from packages.common import timeutil

    added = 0
    source_health: dict[str, dict] = getattr(archive, "_source_health", {})

    for src in list_configured_sources(settings):
        now_utc = timeutil.now_utc()
        if not src.enabled or not src.feed_url:
            source_health[src.slug] = {
                "source_slug": src.slug,
                "status": "DISABLED",
                "checked_at": now_utc,
                "error": None,
                "added": 0,
            }
            continue
        if src.access_method not in ("rss", "html", "json_api"):
            source_health[src.slug] = {
                "source_slug": src.slug,
                "status": "UNSUPPORTED_METHOD",
                "checked_at": now_utc,
                "error": f"Unsupported access_method={src.access_method}",
                "added": 0,
            }
            continue
        try:
            body_text = await fetch_safe_feed(src.feed_url, settings=settings, transport=transport)
            per_source_cap = 5 if src.slug == "gdacs_alerts" else settings.news_max_articles_per_source_per_poll
            raw_entries: list[tuple[str, str, str, str]] = []

            if src.access_method == "rss":
                root = ET.fromstring(body_text)
                rss_items = root.findall(".//item")
                atom_entries = root.findall(".//{http://www.w3.org/2005/Atom}entry") if not rss_items else []
                for item in rss_items[:per_source_cap]:
                    raw_entries.append((
                        (item.findtext("title") or "").strip(),
                        (item.findtext("link") or "").strip(),
                        (item.findtext("description") or "").strip(),
                        (item.findtext("pubDate") or "").strip(),
                    ))
                ns = "{http://www.w3.org/2005/Atom}"
                for entry in atom_entries[:per_source_cap]:
                    link_el = entry.find(f"{ns}link")
                    raw_entries.append((
                        (entry.findtext(f"{ns}title") or "").strip(),
                        (link_el.attrib.get("href", "") if link_el is not None else "").strip(),
                        (entry.findtext(f"{ns}summary") or "").strip(),
                        (entry.findtext(f"{ns}updated") or entry.findtext(f"{ns}published") or "").strip(),
                    ))
            elif src.access_method == "html":
                # Extract public exchange circular links cleanly without external HTML parser deps
                for href, text in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', body_text, re.I | re.S):
                    clean_title = re.sub(r"<[^>]+>", " ", unescape(text)).strip()
                    clean_title = re.sub(r"\s+", " ", clean_title)
                    if len(clean_title) < 12:
                        continue
                    if any(k in (href + " " + clean_title).lower() for k in ("circular", "crude", "energy", "margin", "commodity", "expiry", "holiday")):
                        full_url = urljoin(src.homepage_url, href)
                        raw_entries.append((clean_title[:280], full_url, clean_title[:500], ""))
                        if len(raw_entries) >= per_source_cap:
                            break
            elif src.access_method == "json_api":
                payload = _json.loads(body_text)
                cur = payload.get("current") or {}
                obs_time = str(cur.get("time") or "")
                temp = cur.get("temperature_2m")
                wind = cur.get("wind_speed_10m")
                if temp is not None or wind is not None:
                    title = f"Persian Gulf Marine Weather Observation ({obs_time}): Wind {wind} km/h, Temp {temp} C"
                    raw_entries.append((title, f"{src.feed_url}&t={obs_time}", title, obs_time))

            src_added = 0
            for title, link, desc, pub_raw in raw_entries:
                if not title or not link:
                    continue
                pub_dt = None
                if pub_raw:
                    try:
                        pub_dt = parsedate_to_datetime(pub_raw)
                        if pub_dt.tzinfo is None:
                            pub_dt = pub_dt.replace(tzinfo=timeutil.UTC)
                    except Exception:
                        try:
                            pub_dt = timeutil.parse_iso(pub_raw)
                        except Exception:
                            pub_dt = None
                doc, is_dup = archive.ingest_document(
                    source_slug=src.slug,
                    source_grade=src.source_grade,
                    url=link,
                    title=title,
                    summary=desc[:500] if desc else None,
                    published_at=pub_dt,
                    fetched_at=timeutil.now_utc(),
                )
                if not is_dup:
                    archive.build_event_from_docs([doc], event_occurred_at=pub_dt)
                    added += 1
                    src_added += 1

            source_health[src.slug] = {
                "source_slug": src.slug,
                "status": "HEALTHY",
                "checked_at": timeutil.now_utc(),
                "error": None,
                "added": src_added,
            }
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("News feed poll failed for %s: %s", src.slug, exc)
            source_health[src.slug] = {
                "source_slug": src.slug,
                "status": "FAILED",
                "checked_at": timeutil.now_utc(),
                "error": f"{type(exc).__name__}: {exc}"[:500],
                "added": 0,
            }
            continue
    archive._source_health = source_health
    return added
