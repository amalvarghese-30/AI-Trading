"""Gate 1: Canonical MCX contract specification, exchange calendar & dataset manifest."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import select

from packages.common import timeutil
from packages.db.base import Database
from packages.db.models import MarketCandle

CONTRACT_SPEC_VERSION = "mcx-contract-spec-v1"
MCX_CALENDAR_VERSION = "mcx-cal-2026-v1"

# Known MCX 2026 major weekday exchange closures (authoritative circular subset;
# unverified special sessions are flagged with calendar_uncertainty=True).
KNOWN_MCX_HOLIDAYS_2026: frozenset[date] = frozenset({
    date(2026, 1, 26),  # Republic Day
    date(2026, 3, 25),  # Holi (evening session may open; marked conservative)
    date(2026, 4, 3),   # Good Friday
    date(2026, 5, 1),   # Maharashtra Day
    date(2026, 8, 15),  # Independence Day (weekend)
    date(2026, 10, 2),  # Gandhi Jayanti
    date(2026, 12, 25), # Christmas
})


@dataclass(frozen=True)
class CanonicalContractSpec:
    root: str
    exchange: str
    segment: str
    multiplier_barrels: int
    tick_size_inr: float
    spec_version: str = CONTRACT_SPEC_VERSION


CANONICAL_CONTRACTS: dict[str, CanonicalContractSpec] = {
    "CRUDEOIL": CanonicalContractSpec("CRUDEOIL", "MCX", "MCX_COMM", 100, 1.0),
    "CRUDEOILM": CanonicalContractSpec("CRUDEOILM", "MCX", "MCX_COMM", 10, 1.0),
}


def get_contract_spec(instrument: str) -> CanonicalContractSpec:
    key = instrument.strip().upper()
    if key not in CANONICAL_CONTRACTS:
        raise ValueError(f"Unknown canonical MCX instrument '{instrument}'")
    return CANONICAL_CONTRACTS[key]


def is_mcx_session_timestamp(ts_utc: datetime) -> tuple[bool, str]:
    """Validate whether a UTC timestamp falls inside standard MCX Mon-Fri 09:00-23:55 IST."""

    ist = timeutil.to_ist(ts_utc)
    if ist.weekday() >= 5:
        return False, "WEEKEND_CLOSED"
    if ist.date() in KNOWN_MCX_HOLIDAYS_2026:
        return False, "KNOWN_HOLIDAY"
    minutes = ist.hour * 60 + ist.minute
    if minutes < 9 * 60 or minutes > 23 * 60 + 55:
        return False, "OUTSIDE_SESSION_HOURS"
    return True, "IN_SESSION"


def build_dataset_manifest(db: Database, instrument: str, timeframe: str) -> dict[str, Any]:
    """Build an immutable, reproducible dataset manifest from stored market_candles."""

    spec = get_contract_spec(instrument)
    with db.session() as s:
        rows = s.execute(
            select(MarketCandle)
            .where(MarketCandle.symbol == spec.root, MarketCandle.timeframe == timeframe, MarketCandle.closed.is_(True))
            .order_by(MarketCandle.open_time.asc())
        ).scalars().all()

    if not rows:
        return {
            "instrument": spec.root,
            "timeframe": timeframe,
            "contract_spec_version": CONTRACT_SPEC_VERSION,
            "calendar_version": MCX_CALENDAR_VERSION,
            "bar_count": 0,
            "manifest_hash": None,
            "continuous_series_status": "NO_DATA",
        }

    contracts: dict[str, int] = {}
    providers: set[str] = set()
    sessions_ist: set[str] = set()
    oi_null_count = 0
    out_of_session = 0
    for r in rows:
        cid = f"{r.canonical_symbol}:{r.security_id}"
        contracts[cid] = contracts.get(cid, 0) + 1
        if r.provider:
            providers.add(r.provider)
        if r.open_interest is None:
            oi_null_count += 1
        sessions_ist.add(timeutil.to_ist(r.open_time).date().isoformat())
        ok, _ = is_mcx_session_timestamp(r.open_time)
        if not ok:
            out_of_session += 1

    start_iso = rows[0].open_time.isoformat()
    end_iso = rows[-1].open_time.isoformat()
    payload = {
        "instrument": spec.root,
        "timeframe": timeframe,
        "bar_count": len(rows),
        "start_at": start_iso,
        "end_at": end_iso,
        "contracts": contracts,
        "contract_spec_version": CONTRACT_SPEC_VERSION,
        "calendar_version": MCX_CALENDAR_VERSION,
    }
    mhash = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]
    multi_contract = len(contracts) > 1
    return {
        "dataset_version": f"dsm_{spec.root}_{timeframe}_{mhash}",
        "instrument": spec.root,
        "timeframe": timeframe,
        "multiplier_barrels": spec.multiplier_barrels,
        "tick_size_inr": spec.tick_size_inr,
        "contract_spec_version": CONTRACT_SPEC_VERSION,
        "calendar_version": MCX_CALENDAR_VERSION,
        "calendar_limitation": "Weekday 09:00-23:55 IST + known 2026 major holidays; special MCX Muhurat/evening sessions not auto-detected.",
        "bar_count": len(rows),
        "trading_sessions_ist": len(sessions_ist),
        "actual_start_utc": start_iso,
        "actual_end_utc": end_iso,
        "actual_start_ist": timeutil.to_ist(rows[0].open_time).isoformat(),
        "actual_end_ist": timeutil.to_ist(rows[-1].open_time).isoformat(),
        "contracts_observed": contracts,
        "continuous_series_status": "AVAILABLE_RAW_MULTI_EXPIRY" if multi_contract else "SINGLE_ACTIVE_SECURITY_ID_NO_ROLL_HISTORY",
        "providers": sorted(providers),
        "oi_null_count": oi_null_count,
        "outside_standard_session_bars": out_of_session,
        "manifest_hash": mhash,
        "extracted_at": timeutil.now_utc().isoformat(),
    }


def multi_expiry_readiness_report(db: Database, instrument: str = "CRUDEOIL", timeframe: str = "15m") -> dict[str, Any]:
    """Gate 1: Evaluate multi-expiry contract coverage and readiness tier."""

    mf = build_dataset_manifest(db, instrument, timeframe)
    contracts = mf.get("contracts_observed") or {}
    distinct_expiries = len(contracts)
    sessions = int(mf.get("trading_sessions_ist") or 0)
    if distinct_expiries == 0:
        tier = "BLOCKED_BY_DATA_AVAILABILITY"
    elif distinct_expiries == 1:
        tier = "SINGLE_CONTRACT_EXPLORATION"
    elif distinct_expiries == 2:
        tier = "MULTI_EXPIRY_ACCUMULATING"
    elif sessions >= 40 * distinct_expiries:
        tier = "MULTI_EXPIRY_WALK_FORWARD_ELIGIBLE"
    else:
        tier = "MULTI_EXPIRY_EXPLORATION"
    return {
        **mf,
        "distinct_expiry_count": distinct_expiries,
        "multi_expiry_readiness_tier": tier,
        "cross_expiry_generalisation_status": "ELIGIBLE" if distinct_expiries >= 3 else "BLOCKED_BY_DATA_AVAILABILITY",
    }


_TF_SECONDS_CAL = {"1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "1h": 3600, "1d": 86400}
NON_AUTHENTIC_PROVIDERS = frozenset({
    "mcx-fixture",
    "mcx-synthetic-demo",
    "fixture",
    "test_fixture",
    "synthetic",
    "mock",
})


def _classify_candle_provenance(data_mode: str | Any | None, provider: str | None) -> str:
    """Classify candle provenance strictly against canonical DataMode / AUTHENTIC_DATA_MODES.

    Only LIVE_UPSTREAM and LOCAL_CAPTURE (without contradictory fixture/synthetic provider)
    count as AUTHENTIC. RECORDED_FIXTURE, SYNTHETIC_DEMO, IMPORTED, missing/unknown modes,
    and contradictory provenance are never treated as authentic market data.
    """

    from packages.schemas.enums import AUTHENTIC_DATA_MODES, DataMode

    raw_mode = data_mode.value if isinstance(data_mode, DataMode) else str(data_mode or "").strip().upper()
    prov = str(provider or "").strip().lower()
    parsed_mode: DataMode | None = None
    if raw_mode:
        try:
            parsed_mode = DataMode(raw_mode)
        except ValueError:
            parsed_mode = None

    if parsed_mode in AUTHENTIC_DATA_MODES:
        if prov in NON_AUTHENTIC_PROVIDERS:
            return "UNKNOWN"
        return "AUTHENTIC"
    if parsed_mode == DataMode.RECORDED_FIXTURE:
        return "RECORDED_FIXTURE"
    if parsed_mode == DataMode.SYNTHETIC_DEMO:
        return "SYNTHETIC_DEMO"
    if parsed_mode == DataMode.IMPORTED:
        return "IMPORTED"
    if raw_mode == "FIXTURE" or prov in NON_AUTHENTIC_PROVIDERS:
        return "RECORDED_FIXTURE"
    return "UNKNOWN"


def _missing_intraday_bars(prev_ts: int | None, ts_sec: int, tf_sec: int) -> int:
    if prev_ts is not None and tf_sec < 86400 and (ts_sec - prev_ts) > tf_sec and (ts_sec - prev_ts) <= 6 * 3600:
        return max(0, int((ts_sec - prev_ts) // tf_sec) - 1)
    return 0


def evaluate_multi_expiry_readiness(
    db: Database,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
    *,
    min_bars_per_contract: int = 30,
    min_sessions_per_contract: int = 2,
) -> dict[str, Any]:
    """Phase 8.5 / 8.5.3: Deterministic read-only multi-expiry readiness & data-inventory evaluator.

    Gap diagnostics:
    - ``intraday_gap_bars``: combined stored-row gaps per ``(security_id, data_mode)``.
    - ``authentic_intraday_gap_bars``: gaps between consecutive ``AUTHENTIC`` rows only.
    - ``live_intraday_gap_bars``: gaps between consecutive ``AUTHENTIC`` ``LIVE_UPSTREAM`` rows only.
    """

    from packages.db.models import Contract as ContractRow
    from packages.schemas.enums import DataMode
    from services.research.contract_identity import is_placeholder_security_id

    if min_bars_per_contract <= 0 or min_sessions_per_contract <= 0:
        raise ValueError("min_bars_per_contract and min_sessions_per_contract must be positive integers")

    spec = get_contract_spec(instrument)
    tf_sec = _TF_SECONDS_CAL.get(timeframe, 900)
    with db.session() as s:
        rows = (
            s.execute(
                select(MarketCandle)
                .where(MarketCandle.symbol == spec.root, MarketCandle.timeframe == timeframe, MarketCandle.closed.is_(True))
                .order_by(MarketCandle.open_time.asc())
            )
            .scalars()
            .all()
        )
        contract_rows = (
            s.execute(select(ContractRow).where(ContractRow.underlying_symbol == spec.root)).scalars().all()
        )

    contracts_by_sec: dict[str, ContractRow] = {c.security_id: c for c in contract_rows if c.security_id}
    auth_canonicals: dict[str, set[str]] = {}
    for c in contract_rows:
        if c.security_id and c.canonical_symbol:
            auth_canonicals.setdefault(c.security_id, set()).add(c.canonical_symbol)

    missing_identity_bars = 0
    authentic_bars = 0
    recorded_fixture_bars = 0
    synthetic_demo_bars = 0
    imported_bars = 0
    unknown_provenance_bars = 0
    providers: dict[str, int] = {}
    data_modes: dict[str, int] = {}
    data_statuses: dict[str, int] = {}
    seen_ts_by_stream: dict[tuple[str, str], set[int]] = {}
    modes_by_sec_ts: dict[tuple[str, int], set[str]] = {}
    prev_ts_by_stream: dict[tuple[str, str], int] = {}
    prev_auth_ts_by_stream: dict[tuple[str, str], int] = {}
    duplicate_candles = 0
    gap_count = 0
    authentic_gap_count = 0
    live_gap_count = 0
    per_sec: dict[str, dict[str, Any]] = {}

    for r in rows:
        prov = (r.provider or "unknown").lower()
        mode = (r.data_mode or "unknown").upper()
        dstat = (r.data_status or "unknown").upper()
        providers[prov] = providers.get(prov, 0) + 1
        data_modes[mode] = data_modes.get(mode, 0) + 1
        data_statuses[dstat] = data_statuses.get(dstat, 0) + 1

        prov_class = _classify_candle_provenance(r.data_mode, r.provider)
        if prov_class == "AUTHENTIC":
            authentic_bars += 1
        elif prov_class == "RECORDED_FIXTURE":
            recorded_fixture_bars += 1
        elif prov_class == "SYNTHETIC_DEMO":
            synthetic_demo_bars += 1
        elif prov_class == "IMPORTED":
            imported_bars += 1
        else:
            unknown_provenance_bars += 1

        if is_placeholder_security_id(r.security_id):
            missing_identity_bars += 1
            continue

        sec_id = r.security_id.strip()
        ts_sec = int(r.open_time.timestamp())
        stream_key = (sec_id, mode)

        seen = seen_ts_by_stream.setdefault(stream_key, set())
        if ts_sec in seen:
            duplicate_candles += 1
        else:
            seen.add(ts_sec)
        modes_by_sec_ts.setdefault((sec_id, ts_sec), set()).add(mode)

        gap_count += _missing_intraday_bars(prev_ts_by_stream.get(stream_key), ts_sec, tf_sec)
        prev_ts_by_stream[stream_key] = ts_sec

        if prov_class == "AUTHENTIC":
            auth_missing = _missing_intraday_bars(prev_auth_ts_by_stream.get(stream_key), ts_sec, tf_sec)
            authentic_gap_count += auth_missing
            if mode == DataMode.LIVE_UPSTREAM.value:
                live_gap_count += auth_missing
            prev_auth_ts_by_stream[stream_key] = ts_sec

        bucket = per_sec.setdefault(
            sec_id,
            {
                "security_id": sec_id,
                "canonical_symbols": set(),
                "real_canonical_symbols": set(),
                "bar_count": 0,
                "authentic_bar_count": 0,
                "fixture_bar_count": 0,
                "imported_bar_count": 0,
                "unknown_provenance_bar_count": 0,
                "sessions_ist": set(),
                "authentic_sessions_ist": set(),
                "earliest_utc": r.open_time,
                "latest_utc": r.open_time,
            },
        )
        if r.canonical_symbol:
            bucket["canonical_symbols"].add(r.canonical_symbol)
            if prov_class == "AUTHENTIC":
                bucket["real_canonical_symbols"].add(r.canonical_symbol)
                auth_canonicals.setdefault(sec_id, set()).add(r.canonical_symbol)
        bucket["bar_count"] += 1
        sess_date = timeutil.to_ist(r.open_time).date().isoformat()
        bucket["sessions_ist"].add(sess_date)
        if prov_class == "AUTHENTIC":
            bucket["authentic_bar_count"] += 1
            bucket["authentic_sessions_ist"].add(sess_date)
        elif prov_class in ("RECORDED_FIXTURE", "SYNTHETIC_DEMO"):
            bucket["fixture_bar_count"] += 1
        elif prov_class == "IMPORTED":
            bucket["imported_bar_count"] += 1
        else:
            bucket["unknown_provenance_bar_count"] += 1

        if r.open_time < bucket["earliest_utc"]:
            bucket["earliest_utc"] = r.open_time
        if r.open_time > bucket["latest_utc"]:
            bucket["latest_utc"] = r.open_time

    cross_mode_overlaps = sum(1 for modes in modes_by_sec_ts.values() if len(modes) > 1)
    conflicts = {sid: sorted(syms) for sid, syms in auth_canonicals.items() if len(syms) > 1}

    authentic_contracts = [b for b in per_sec.values() if b["authentic_bar_count"] > 0]
    missing_contract_meta = [b["security_id"] for b in authentic_contracts if b["security_id"] not in contracts_by_sec]
    qualified_contracts = [
        b
        for b in authentic_contracts
        if b["security_id"] in contracts_by_sec
        and b["authentic_bar_count"] >= min_bars_per_contract
        and len(b["authentic_sessions_ist"]) >= min_sessions_per_contract
    ]

    fixture_bars = recorded_fixture_bars + synthetic_demo_bars
    if conflicts:
        state = "CONTRACT_IDENTITY_CONFLICT"
        reason = f"Conflicting canonical symbols detected in authoritative metadata: {conflicts}"
    elif not rows or len(authentic_contracts) < 2:
        state = "BLOCKED_BY_DATA_AVAILABILITY"
        if (len(rows) - authentic_bars) > 0 and len(per_sec) >= 2 and len(authentic_contracts) < 2:
            reason = "Only non-authentic (fixture/synthetic/imported/unknown) multi-contract rows present; authentic multi-expiry history unavailable"
        else:
            reason = f"Only {len(authentic_contracts)} distinct authentic contract(s) with closed candles (need >= 2)"
    elif missing_contract_meta:
        state = "CONTRACT_METADATA_INCOMPLETE"
        reason = f"Missing ContractRow metadata for authentic security_id(s): {sorted(missing_contract_meta)}"
    elif len(qualified_contracts) < 2:
        state = "INSUFFICIENT_MULTI_EXPIRY_HISTORY"
        reason = (
            f"Only {len(qualified_contracts)} contract(s) meet minimum {min_bars_per_contract} authentic bars "
            f"and {min_sessions_per_contract} authentic IST sessions"
        )
    else:
        state = "READY_FOR_RESEARCH_VALIDATION"
        reason = f"{len(qualified_contracts)} verified authentic contracts meet history and metadata criteria"

    return {
        "instrument": spec.root,
        "timeframe": timeframe,
        "readiness_state": state,
        "reason": reason,
        "evaluated_at": timeutil.now_utc().isoformat(),
        "inventory": {
            "total_bars": len(rows),
            "authentic_bars": authentic_bars,
            "non_authentic_bars": len(rows) - authentic_bars,
            "real_bars": authentic_bars,
            "fixture_bars": fixture_bars,
            "recorded_fixture_bars": recorded_fixture_bars,
            "synthetic_demo_bars": synthetic_demo_bars,
            "imported_bars": imported_bars,
            "unknown_provenance_bars": unknown_provenance_bars,
            "missing_identity_bars": missing_identity_bars,
            "distinct_candle_security_ids": len(per_sec),
            "distinct_real_security_ids": len(authentic_contracts),
            "contract_metadata_rows": len(contract_rows),
            "duplicate_candles": duplicate_candles,
            "cross_mode_timestamp_overlaps": cross_mode_overlaps,
            "out_of_order_timestamps": None,
            "ordering_status": "NOT_MEASURABLE_FROM_NORMALIZED_TABLE",
            "ordering_reason": "MarketCandle has no source ingestion sequence; query sorts by open_time ASC",
            "intraday_gap_bars": gap_count,
            "authentic_intraday_gap_bars": authentic_gap_count,
            "live_intraday_gap_bars": live_gap_count,
            "providers": providers,
            "data_modes": data_modes,
            "data_statuses": data_statuses,
        },
        "contracts": [
            {
                "security_id": b["security_id"],
                "canonical_symbols": sorted(b["canonical_symbols"]),
                "real_canonical_symbols": sorted(b["real_canonical_symbols"]),
                "has_contract_metadata": b["security_id"] in contracts_by_sec,
                "expiry_date": (
                    contracts_by_sec[b["security_id"]].expiry_date.isoformat()
                    if b["security_id"] in contracts_by_sec
                    else None
                ),
                "bar_count": b["bar_count"],
                "authentic_bar_count": b["authentic_bar_count"],
                "real_bar_count": b["authentic_bar_count"],
                "fixture_bar_count": b["fixture_bar_count"],
                "imported_bar_count": b["imported_bar_count"],
                "unknown_provenance_bar_count": b["unknown_provenance_bar_count"],
                "sessions_ist": len(b["sessions_ist"]),
                "authentic_sessions_ist": len(b["authentic_sessions_ist"]),
                "real_sessions_ist": len(b["authentic_sessions_ist"]),
                "has_authentic_data": b["authentic_bar_count"] > 0,
                "is_fixture_only": b["authentic_bar_count"] == 0 and b["fixture_bar_count"] > 0,
                "earliest_utc": b["earliest_utc"].isoformat(),
                "latest_utc": b["latest_utc"].isoformat(),
            }
            for b in sorted(per_sec.values(), key=lambda x: x["security_id"])
        ],
    }


def build_continuous_series(
    db: Database,
    *,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
    roll_days_before_expiry: int = 3,
    adjustment_method: str = "UNADJUSTED_SPLICE",
) -> dict[str, Any]:
    """Gate 2: Deterministic calendar-roll continuous series builder (never alters raw bars)."""

    spec = get_contract_spec(instrument)
    policy_version = f"cal-roll-{roll_days_before_expiry}d-v1"
    with db.session() as s:
        rows = s.execute(
            select(MarketCandle)
            .where(MarketCandle.symbol == spec.root, MarketCandle.timeframe == timeframe, MarketCandle.closed.is_(True))
            .order_by(MarketCandle.open_time.asc())
        ).scalars().all()

    distinct_contracts = sorted({f"{r.canonical_symbol}:{r.security_id}" for r in rows})
    if len(distinct_contracts) <= 1:
        return {
            "instrument": spec.root,
            "timeframe": timeframe,
            "policy_version": policy_version,
            "adjustment_method": adjustment_method,
            "status": "SINGLE_EXPIRY_ONLY",
            "contracts_observed": distinct_contracts,
            "roll_events": [],
            "bar_count": len(rows),
            "note": "Only one active contract observed; no roll splice required or fabricated.",
        }

    # Group by (open_time) selecting earliest unexpired contract not within roll_days_before_expiry
    by_ts: dict[datetime, list[MarketCandle]] = {}
    for r in rows:
        by_ts.setdefault(r.open_time, []).append(r)

    spliced: list[dict[str, Any]] = []
    roll_events: list[dict[str, Any]] = []
    prev_cid: str | None = None
    prev_close: float | None = None
    cum_adj = 0.0

    for ts in sorted(by_ts.keys()):
        candidates = sorted(by_ts[ts], key=lambda x: x.canonical_symbol)
        chosen = candidates[0]
        for cand in candidates:
            exp_str = cand.canonical_symbol.split("@")[-1][:10]
            try:
                exp_d = date.fromisoformat(exp_str)
                days_to_exp = (exp_d - timeutil.to_ist(ts).date()).days
                if days_to_exp > roll_days_before_expiry:
                    chosen = cand
                    break
            except ValueError:
                continue
        cid = f"{chosen.canonical_symbol}:{chosen.security_id}"
        if prev_cid is not None and cid != prev_cid and prev_close is not None:
            gap = round(chosen.open - prev_close, 4)
            if adjustment_method == "BACK_ADJUSTED":
                cum_adj += gap
            roll_events.append(
                {
                    "roll_at": ts.isoformat(),
                    "from_contract": prev_cid,
                    "to_contract": cid,
                    "roll_gap_inr": gap,
                    "policy_version": policy_version,
                }
            )
        adj = cum_adj if adjustment_method == "BACK_ADJUSTED" else 0.0
        spliced.append({"timestamp": ts.isoformat(), "contract": cid, "raw_close": chosen.close, "adjusted_close": round(chosen.close - adj, 4)})
        prev_cid = cid
        prev_close = chosen.close

    return {
        "instrument": spec.root,
        "timeframe": timeframe,
        "policy_version": policy_version,
        "adjustment_method": adjustment_method,
        "status": "DERIVED_MULTI_EXPIRY",
        "contracts_observed": distinct_contracts,
        "roll_events": roll_events,
        "bar_count": len(spliced),
    }
