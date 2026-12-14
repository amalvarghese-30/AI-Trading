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
