"""Authoritative database-backed contract identity verification (single source of truth)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from packages.db.base import Database
from packages.db.models import Contract as ContractRow, MarketCandle

PLACEHOLDER_SECURITY_IDS = frozenset({"", "unknown", "none", "null", "placeholder"})


@dataclass(frozen=True)
class ContractVerificationResult:
    status: str  # VERIFIED | MISSING_CONTRACT_ID | UNVERIFIED_CONTRACT_ID | CONTRACT_AMBIGUOUS | CANONICAL_CONFLICT
    security_id: str | None
    canonical_symbol: str | None
    reason: str


def is_placeholder_security_id(security_id: str | None) -> bool:
    if security_id is None:
        return True
    return security_id.strip().lower() in PLACEHOLDER_SECURITY_IDS


def load_authoritative_contract_index(
    db: Database,
    pairs: set[tuple[str, str]] | None = None,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Batch-load authoritative contract metadata from MarketCandle and ContractRow.

    Returns a mapping keyed by (INSTRUMENT, timeframe) containing:
    - candle_ids: set[str]
    - contract_ids: set[str]
    - known_ids: set[str]
    - canonical_map: dict[str, str | None]
    - conflicts: dict[str, list[str]]
    """

    norm_pairs = {(inst.upper(), tf) for inst, tf in (pairs or set())}
    instruments = {inst for inst, _tf in norm_pairs}

    with db.session() as s:
        candle_stmt = select(
            MarketCandle.symbol,
            MarketCandle.timeframe,
            MarketCandle.security_id,
            MarketCandle.canonical_symbol,
        ).where(MarketCandle.closed.is_(True)).distinct()
        if instruments:
            candle_stmt = candle_stmt.where(MarketCandle.symbol.in_(instruments))
        candle_rows = s.execute(candle_stmt).all()

        contract_stmt = select(
            ContractRow.underlying_symbol,
            ContractRow.security_id,
            ContractRow.canonical_symbol,
        ).distinct()
        if instruments:
            contract_stmt = contract_stmt.where(ContractRow.underlying_symbol.in_(instruments))
        contract_rows = s.execute(contract_stmt).all()

    # Build per-instrument contract_row map
    contracts_by_inst: dict[str, dict[str, set[str]]] = {}
    for inst_raw, sec_id, can_sym in contract_rows:
        if not sec_id:
            continue
        inst = str(inst_raw).upper()
        cmap = contracts_by_inst.setdefault(inst, {})
        cset = cmap.setdefault(sec_id, set())
        if can_sym:
            cset.add(can_sym)

    candles_by_pair: dict[tuple[str, str], dict[str, set[str]]] = {}
    for inst_raw, tf, sec_id, can_sym in candle_rows:
        if not sec_id:
            continue
        key = (str(inst_raw).upper(), str(tf))
        if norm_pairs and key not in norm_pairs:
            continue
        cmap = candles_by_pair.setdefault(key, {})
        cset = cmap.setdefault(sec_id, set())
        if can_sym:
            cset.add(can_sym)

    all_keys = set(norm_pairs) | set(candles_by_pair.keys())
    if not norm_pairs:
        # Include any instrument from ContractRow even if no candles exist yet (with empty timeframe sentinel only when requested)
        pass

    index: dict[tuple[str, str], dict[str, Any]] = {}
    for inst, tf in all_keys:
        c_map = candles_by_pair.get((inst, tf), {})
        r_map = contracts_by_inst.get(inst, {})
        candle_ids = set(c_map.keys())
        contract_ids = set(r_map.keys())
        known_ids = candle_ids | contract_ids

        canonical_map: dict[str, str | None] = {}
        conflicts: dict[str, list[str]] = {}
        for sec_id in known_ids:
            canonicals = set(c_map.get(sec_id, set())) | set(r_map.get(sec_id, set()))
            if len(canonicals) > 1:
                conflicts[sec_id] = sorted(canonicals)
                canonical_map[sec_id] = None
            elif len(canonicals) == 1:
                canonical_map[sec_id] = next(iter(canonicals))
            else:
                canonical_map[sec_id] = None

        index[(inst, tf)] = {
            "candle_ids": candle_ids,
            "contract_ids": contract_ids,
            "known_ids": known_ids,
            "canonical_map": canonical_map,
            "conflicts": conflicts,
        }
    return index


def verify_supplied_contract_identity(
    db: Database,
    instrument: str,
    timeframe: str,
    supplied_security_id: str | None,
    *,
    index: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> ContractVerificationResult:
    """Verify an explicitly supplied security_id against authoritative persisted metadata."""

    if is_placeholder_security_id(supplied_security_id):
        return ContractVerificationResult(
            status="MISSING_CONTRACT_ID",
            security_id=None,
            canonical_symbol=None,
            reason="Missing, empty, or placeholder security_id",
        )

    cleaned = supplied_security_id.strip()  # type: ignore[union-attr]
    inst = instrument.upper()
    if index is None or (inst, timeframe) not in index:
        index = load_authoritative_contract_index(db, {(inst, timeframe)})
    entry = index.get((inst, timeframe), {})
    known_ids: set[str] = entry.get("known_ids", set())
    conflicts: dict[str, list[str]] = entry.get("conflicts", {})
    canonical_map: dict[str, str | None] = entry.get("canonical_map", {})

    if not known_ids or cleaned not in known_ids:
        return ContractVerificationResult(
            status="UNVERIFIED_CONTRACT_ID",
            security_id=cleaned,
            canonical_symbol=None,
            reason=f"Unverified security_id '{cleaned}' for {inst} {timeframe}",
        )
    if cleaned in conflicts:
        return ContractVerificationResult(
            status="CANONICAL_CONFLICT",
            security_id=cleaned,
            canonical_symbol=None,
            reason=f"CANONICAL_CONFLICT: conflicting canonical_symbol values for '{cleaned}': {conflicts[cleaned]}",
        )
    return ContractVerificationResult(
        status="VERIFIED",
        security_id=cleaned,
        canonical_symbol=canonical_map.get(cleaned),
        reason="VERIFIED",
    )


def resolve_verified_security_id(
    db: Database,
    instrument: str,
    timeframe: str,
    supplied_security_id: str | None,
    *,
    index: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> tuple[str, str | None]:
    """Validate or deterministically resolve security_id and canonical_symbol against stored metadata.

    Fails closed on missing/unverified IDs, canonical conflicts, or ambiguous multi-contract states.
    """

    inst = instrument.upper()
    if supplied_security_id is not None:
        res = verify_supplied_contract_identity(db, inst, timeframe, supplied_security_id, index=index)
        if res.status != "VERIFIED" or not res.security_id:
            raise ValueError(res.reason)
        return res.security_id, res.canonical_symbol

    if index is None or (inst, timeframe) not in index:
        index = load_authoritative_contract_index(db, {(inst, timeframe)})
    entry = index.get((inst, timeframe), {})
    candle_ids: set[str] = entry.get("candle_ids", set())
    contract_ids: set[str] = entry.get("contract_ids", set())
    known_ids: set[str] = entry.get("known_ids", set())
    conflicts: dict[str, list[str]] = entry.get("conflicts", {})
    canonical_map: dict[str, str | None] = entry.get("canonical_map", {})

    if not known_ids:
        raise ValueError(f"Missing security_id and no verified contract metadata stored for {inst} {timeframe}")

    only_id: str | None = None
    if len(candle_ids) == 1:
        only_id = next(iter(candle_ids))
    elif len(candle_ids) == 0 and len(contract_ids) == 1:
        only_id = next(iter(contract_ids))

    if only_id is not None:
        if only_id in conflicts:
            raise ValueError(f"CANONICAL_CONFLICT: conflicting canonical_symbol values for '{only_id}': {conflicts[only_id]}")
        return only_id, canonical_map.get(only_id)

    raise ValueError(
        f"CONTRACT_AMBIGUOUS: multiple contracts exist for {inst} {timeframe} ({sorted(known_ids)}); specify security_id explicitly"
    )
