"""Phase 8: Prospective shadow engine, hypothesis registry, multi-expiry generalisation & robustness."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
from datetime import datetime, timedelta
from typing import Any, Callable

import numpy as np
from sqlalchemy import func, select

from packages.common import timeutil
from packages.common.ids import new_id
from packages.db.base import Database
from packages.db.models import Contract as ContractRow, HypothesisRegistryRow, MarketCandle, ShadowDecisionRow
from packages.schemas.market import Candle
from services.feature_engine.indicators import compute_features
from services.market_data.contract_calendar import get_contract_spec, is_mcx_session_timestamp, multi_expiry_readiness_report
from services.research.phase7_validation import (
    run_agent_independence_study,
    run_dependence_aware_ml_validation,
    run_regime_strategy_validation,
)
from services.research.regime import REGIME_METHOD_VERSION, analyze_regimes, classify_regime_series
from services.strategies.ml_baseline import LogisticDirectionModel, build_feature_matrix


def _hash_dict(d: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(d, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:24]


_TF_SECONDS = {"1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "1h": 3600, "1d": 86400}


logger = logging.getLogger(__name__)


def resolve_verified_security_id(
    db: Database,
    instrument: str,
    timeframe: str,
    supplied_security_id: str | None,
) -> tuple[str, str | None]:
    """Validate or deterministically resolve security_id and canonical_symbol against stored metadata.

    Fails closed if multiple contracts exist and security_id is omitted (never picks sorted[0]).
    """

    inst = instrument.upper()
    with db.session() as s:
        candle_rows = s.execute(
            select(MarketCandle.security_id, MarketCandle.canonical_symbol)
            .where(MarketCandle.symbol == inst, MarketCandle.timeframe == timeframe, MarketCandle.closed.is_(True))
            .distinct()
        ).all()
        contract_rows = s.execute(
            select(ContractRow.security_id, ContractRow.canonical_symbol)
            .where(ContractRow.underlying_symbol == inst)
            .distinct()
        ).all()

    known_map: dict[str, str | None] = {}
    candle_ids: set[str] = set()
    for sec_id, can_sym in candle_rows:
        if sec_id:
            candle_ids.add(sec_id)
            known_map.setdefault(sec_id, can_sym)
    contract_ids: set[str] = set()
    for sec_id, can_sym in contract_rows:
        if sec_id:
            contract_ids.add(sec_id)
            if can_sym:
                known_map[sec_id] = can_sym
            else:
                known_map.setdefault(sec_id, None)

    if supplied_security_id is not None:
        cleaned = supplied_security_id.strip()
        if cleaned.lower() in ("unknown", "none", "null", "placeholder", ""):
            raise ValueError("Invalid or placeholder security_id")
        if not known_map:
            raise ValueError(f"No verified contract metadata stored for {inst} {timeframe}")
        if cleaned not in known_map:
            raise ValueError(f"Unverified security_id '{cleaned}' for {inst} {timeframe}; known={sorted(known_map)}")
        return cleaned, known_map[cleaned]

    if not known_map:
        raise ValueError(f"Missing security_id and no verified contract metadata stored for {inst} {timeframe}")
    if len(candle_ids) == 1:
        only_id = next(iter(candle_ids))
        return only_id, known_map[only_id]
    if len(candle_ids) == 0 and len(contract_ids) == 1:
        only_id = next(iter(contract_ids))
        return only_id, known_map[only_id]
    raise ValueError(
        f"CONTRACT_AMBIGUOUS: multiple contracts exist for {inst} {timeframe} ({sorted(known_map)}); specify security_id explicitly"
    )


_resolve_verified_security_id = resolve_verified_security_id


def record_idempotent_shadow_decision(
    db: Database,
    *,
    instrument: str,
    timeframe: str,
    security_id: str | None = None,
    regime: str,
    direction: str,
    entry_price: float | None,
    feature_cutoff_at,
    strategy_id: str = "ensemble",
    policy_version: str = "shadow-v1",
    no_trade_reason: str | None = None,
    dataset_version: str | None = None,
    risk_verdict: str = "NOT_EVALUATED",
    horizon_bars: int = 4,
    overlap_group_id: str | None = None,
    require_verified_contract: bool = True,
) -> dict[str, Any]:
    """Gate 3: Persist an idempotent shadow decision (never invokes PaperBroker or live broker)."""

    spec = get_contract_spec(instrument)
    if require_verified_contract:
        verified_sec_id, _ = _resolve_verified_security_id(db, spec.root, timeframe, security_id)
    else:
        verified_sec_id = security_id or ""
    dkey = _hash_dict({
        "instrument": spec.root,
        "security_id": verified_sec_id,
        "timeframe": timeframe,
        "bar": feature_cutoff_at.isoformat(),
        "strategy_id": strategy_id,
        "policy_version": policy_version,
    })
    tf_sec = _TF_SECONDS.get(timeframe, 900)
    horizon_sec = max(1, horizon_bars) * tf_sec
    bucket_idx = int(feature_cutoff_at.timestamp() // horizon_sec)
    default_overlap_group = _hash_dict({
        "instrument": spec.root,
        "security_id": verified_sec_id,
        "strategy_id": strategy_id,
        "timeframe": timeframe,
        "policy_version": policy_version,
        "bucket": bucket_idx,
    })[:16]

    with db.session() as s:
        existing = s.execute(select(ShadowDecisionRow).where(ShadowDecisionRow.decision_key == dkey)).scalar_one_or_none()
        if existing is not None:
            return {
                "decision_id": existing.decision_id,
                "decision_key": dkey,
                "security_id": existing.security_id,
                "deduplicated": True,
                "status": existing.status,
                "direction": existing.direction,
            }
        did = new_id("shd")
        now = timeutil.now_utc()
        dir_up = direction.upper()
        status = "OPEN" if dir_up in ("BUY", "SELL") and entry_price else "ABSTAINED"
        row = ShadowDecisionRow(
            decision_id=did,
            decision_key=dkey,
            instrument=spec.root,
            security_id=verified_sec_id or None,
            timeframe=timeframe,
            dataset_version=dataset_version,
            regime=regime,
            regime_version=REGIME_METHOD_VERSION,
            direction=dir_up,
            entry_price=entry_price,
            outcome_horizon_bars=horizon_bars,
            overlap_group_id=overlap_group_id or default_overlap_group,
            cost_schedule_version="mcx-crude-2026-v1",
            risk_verdict=risk_verdict,
            no_trade_reason=no_trade_reason,
            feature_cutoff_at=feature_cutoff_at,
            created_at=now,
            status=status,
        )
        s.add(row)
        return {
            "decision_id": did,
            "decision_key": dkey,
            "security_id": verified_sec_id or None,
            "overlap_group_id": row.overlap_group_id,
            "deduplicated": False,
            "status": status,
            "direction": dir_up,
            "feature_cutoff_at": feature_cutoff_at.isoformat(),
        }


def shadow_readiness_summary(db: Database) -> dict[str, Any]:
    """Gate 3: Compute raw vs horizon-aware non-overlapping shadow counts and readiness tier."""

    with db.session() as s:
        rows = s.execute(select(ShadowDecisionRow).order_by(ShadowDecisionRow.feature_cutoff_at.asc())).scalars().all()

    total = len(rows)
    abstained = sum(1 for r in rows if r.status == "ABSTAINED" or r.direction == "NO_TRADE")
    reconciled = [r for r in rows if r.status == "RECONCILED"]

    # Deterministic greedy non-overlapping selection per (instrument, security_id, timeframe)
    independent_count = 0
    by_stream: dict[tuple[str, str, str], list[ShadowDecisionRow]] = {}
    for r in reconciled:
        by_stream.setdefault((r.instrument, r.security_id or "", r.timeframe), []).append(r)

    for (_inst, _sec, tf), group in by_stream.items():
        group.sort(key=lambda x: x.feature_cutoff_at)
        tf_sec = _TF_SECONDS.get(tf, 900)
        next_free_at = None
        for r in group:
            if next_free_at is not None and r.feature_cutoff_at < next_free_at:
                continue
            independent_count += 1
            h_bars = r.outcome_horizon_bars or 4
            next_free_at = r.outcome_at if r.outcome_at else (r.feature_cutoff_at + timedelta(seconds=h_bars * tf_sec))

    sessions_all = {timeutil.to_ist(r.feature_cutoff_at).date().isoformat() for r in rows}
    sessions_reconciled = {timeutil.to_ist(r.feature_cutoff_at).date().isoformat() for r in reconciled}

    n_sessions = len(sessions_all)
    if n_sessions >= 60 and independent_count >= 100:
        label = "EVALUATION_ELIGIBLE"
    elif total >= 10:
        label = "EXPLORATORY"
    else:
        label = "COLLECTING"

    return {
        "readiness_status": label,
        "raw_decisions": total,
        "abstained_or_no_trade": abstained,
        "no_trade_rate": round(abstained / total, 4) if total else None,
        "reconciled_outcomes": len(reconciled),
        "non_overlapping_outcomes": independent_count,
        "distinct_sessions_ist": n_sessions,
        "sessions_with_reconciled_outcomes": len(sessions_reconciled),
        "thresholds": {"min_sessions": 60, "min_non_overlapping_outcomes": 100},
    }


def register_hypothesis(
    db: Database,
    *,
    family: str,
    title: str,
    strategy_id: str,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
    primary_metric: str = "net_expectancy_inr",
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Gate 4: Pre-register an immutable hypothesis before evaluating outcomes."""

    spec = get_contract_spec(instrument)
    clean_p = dict(params or {})
    chash = _hash_dict({
        "family": family,
        "strategy_id": strategy_id,
        "instrument": spec.root,
        "timeframe": timeframe,
        "primary_metric": primary_metric,
        "params": clean_p,
    })
    hid = new_id("hyp")
    now = timeutil.now_utc()
    with db.session() as s:
        row = HypothesisRegistryRow(
            hypothesis_id=hid,
            family=family,
            title=title[:500],
            strategy_id=strategy_id,
            instrument=spec.root,
            timeframe=timeframe,
            primary_metric=primary_metric,
            cost_schedule_version="mcx-crude-2026-v1",
            config_hash=chash,
            params_json=clean_p,
            status="REGISTERED",
            created_at=now,
        )
        s.add(row)
    return {"hypothesis_id": hid, "family": family, "config_hash": chash, "status": "REGISTERED"}


def list_hypotheses(db: Database, *, limit: int = 50) -> list[dict[str, Any]]:
    with db.session() as s:
        rows = s.execute(select(HypothesisRegistryRow).order_by(HypothesisRegistryRow.created_at.desc()).limit(limit)).scalars().all()
        return [
            {
                "hypothesis_id": r.hypothesis_id,
                "family": r.family,
                "title": r.title,
                "strategy_id": r.strategy_id,
                "instrument": r.instrument,
                "timeframe": r.timeframe,
                "primary_metric": r.primary_metric,
                "cost_schedule_version": r.cost_schedule_version,
                "config_hash": r.config_hash,
                "status": r.status,
                "result_summary": r.result_summary,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


def holm_bonferroni_adjust(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni step-down adjusted p-values for family-wise error control."""

    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adj = [0.0] * m
    prev = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        val = min(1.0, max(prev, p * (m - rank)))
        adj[orig_idx] = round(val, 6)
        prev = val
    return adj


def run_strategy_generalisation(
    db: Database,
    candles: list[Candle],
    *,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
    hypothesis_id: str | None = None,
) -> dict[str, Any]:
    """Gate 4: Strategy generalisation check with explicit multi-expiry readiness gate."""

    readiness = multi_expiry_readiness_report(db, instrument, timeframe)
    distinct_exp = int(readiness.get("distinct_expiry_count") or 0)
    val = run_regime_strategy_validation(candles, instrument=instrument, timeframe=timeframe, use_cost_model=True)
    status = "UNSEEN_EXPIRY_VALIDATION_PENDING" if distinct_exp < 2 else "EXPLORATORY_ONLY"
    out = {
        **val,
        "distinct_expiry_count": distinct_exp,
        "multi_expiry_readiness_tier": readiness.get("multi_expiry_readiness_tier"),
        "generalisation_status": status,
        "hypothesis_id": hypothesis_id,
    }
    if hypothesis_id:
        with db.session() as s:
            hr = s.get(HypothesisRegistryRow, hypothesis_id)
            if hr:
                hr.status = "EVALUATED"
                hr.result_summary = {"generalisation_status": status, "splits": val.get("splits"), "hypothesis_count": val.get("hypothesis_count")}
    return out


def run_regime_robustness_study(candles: list[Candle], *, instrument: str = "CRUDEOIL", timeframe: str = "15m") -> dict[str, Any]:
    """Gate 5: Evaluate regime flicker rate, unknown coverage, and split-half drift."""

    pts = classify_regime_series(candles)
    n = len(pts)
    if n < 60:
        return {"instrument": instrument, "timeframe": timeframe, "status": "INSUFFICIENT_SAMPLE", "observations": n}
    switches = sum(1 for i in range(1, n) if pts[i].regime != pts[i - 1].regime)
    unknowns = sum(1 for p in pts if p.regime == "UNKNOWN_OR_INSUFFICIENT_DATA")
    mid = n // 2
    first_half = analyze_regimes(candles[:mid], instrument=instrument, timeframe=timeframe).get("distribution", {})
    second_half = analyze_regimes(candles[mid:], instrument=instrument, timeframe=timeframe).get("distribution", {})
    return {
        "instrument": instrument.upper(),
        "timeframe": timeframe,
        "method_version": REGIME_METHOD_VERSION,
        "observations": n,
        "flicker_rate": round(switches / max(n - 1, 1), 4),
        "unknown_coverage_pct": round((unknowns / n) * 100.0, 2),
        "first_half_distribution": first_half,
        "second_half_distribution": second_half,
        "status": "EXPLORATORY_ONLY",
    }


def run_ml_generalisation_study(candles: list[Candle], *, instrument: str = "CRUDEOIL", timeframe: str = "15m") -> dict[str, Any]:
    """Gate 7: Dependence-aware ML evaluation with block-size sensitivity (6, 12, 24)."""

    base = run_dependence_aware_ml_validation(candles, instrument=instrument, timeframe=timeframe)
    if base.get("model_status") == "INSUFFICIENT_DATA":
        return base

    # Block-size sensitivity across block lengths 6, 12, 24 on expanding folds
    closed = sorted((c for c in candles if c.closed), key=lambda c: c.time_ms)
    X, y, _ = build_feature_matrix(closed)
    probs: list[float] = []
    actuals: list[int] = []
    for idx in range(15, len(X), 3):
        mdl = LogisticDirectionModel()
        mdl.fit(X[:idx], y[:idx])
        probs.append(mdl.predict_one(X[idx]).prob_up)
        actuals.append(int(y[idx]))
    correct_arr = np.array([1.0 if (p >= 0.5) == bool(a) else 0.0 for p, a in zip(probs, actuals)], dtype=float)
    total = len(correct_arr)
    block_sensitivity = {}
    for bsz in (6, 12, 24):
        rng = np.random.default_rng(42)
        n_blk = max(1, math.ceil(total / bsz))
        max_st = max(1, total - bsz + 1)
        boots = sorted(
            float(np.mean(np.concatenate([correct_arr[s : s + bsz] for s in rng.integers(0, max_st, size=n_blk)])[:total]))
            for _ in range(500)
        )
        block_sensitivity[f"block_{bsz}"] = [round(boots[int(0.025 * len(boots))], 4), round(boots[int(0.975 * len(boots))], 4)]

    return {
        **base,
        "block_size_sensitivity_ci_95": block_sensitivity,
        "bootstrap_replications": 500,
        "governance_status": "RESEARCH_ONLY_NO_PROMOTION",
    }


class ProspectiveShadowObserver:
    """Owner-controlled scheduled shadow observer (disabled by default; never places orders).

    Interval policy: `interval_seconds` (validated within 60..3600s) is measured from `last_attempt_at`
    so transient failures, session-closed checks, or insufficient-candle checks do not create a
    tight 60s retry loop. The first eligible call after startup/enablement runs immediately when
    `last_attempt_at` is unset. Concurrent invocations are skipped non-blockingly via `threading.Lock`.
    """

    def __init__(
        self,
        db: Database,
        backfill_service,
        *,
        enabled: bool = False,
        interval_seconds: int = 900,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not (60 <= int(interval_seconds) <= 3600):
            raise ValueError(f"interval_seconds must be between 60 and 3600, got {interval_seconds}")
        self._db = db
        self._backfill = backfill_service
        self._enabled = enabled
        self._interval_seconds = int(interval_seconds)
        self._clock = clock or timeutil.now_utc
        self._lock = threading.Lock()
        self._observed_count = 0
        self._abstained_count = 0
        self._last_attempt_at: datetime | None = None
        self._last_observed_at: datetime | None = None
        self._last_outcome: str | None = None
        self._last_skip_reason: str | None = None
        self._last_error: str | None = None
        self._selected_security_id: str | None = None
        self._selected_canonical_symbol: str | None = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self) -> None:
        self._enabled = True
        self._last_error = None
        self._last_skip_reason = None

    def stop(self) -> None:
        self._enabled = False
        self._last_outcome = "STOPPED"
        self._last_skip_reason = "OBSERVER_DISABLED"

    def status(self) -> dict[str, Any]:
        next_eligible = (
            (self._last_attempt_at + timedelta(seconds=self._interval_seconds)).isoformat()
            if self._last_attempt_at is not None
            else None
        )
        return {
            "enabled": self._enabled,
            "interval_seconds": self._interval_seconds,
            "observed_count": self._observed_count,
            "abstained_count": self._abstained_count,
            "last_attempt_at": self._last_attempt_at.isoformat() if self._last_attempt_at else None,
            "last_observed_at": self._last_observed_at.isoformat() if self._last_observed_at else None,
            "next_eligible_at": next_eligible,
            "last_outcome": self._last_outcome,
            "last_skip_reason": self._last_skip_reason,
            "last_error": self._last_error,
            "selected_security_id": self._selected_security_id,
            "selected_canonical_symbol": self._selected_canonical_symbol,
        }

    def observe_once(
        self,
        instrument: str = "CRUDEOIL",
        timeframe: str = "15m",
        *,
        security_id: str | None = None,
        force: bool = False,
        respect_interval: bool = True,
    ) -> dict[str, Any] | None:
        if not self._enabled and not force:
            return None

        if not self._lock.acquire(blocking=False):
            return {"status": "SKIPPED_CONCURRENT", "reason": "Observation already in progress"}

        try:
            now = self._clock()
            if respect_interval and not force and self._last_attempt_at is not None:
                elapsed = (now - self._last_attempt_at).total_seconds()
                if elapsed < self._interval_seconds:
                    next_eligible = (self._last_attempt_at + timedelta(seconds=self._interval_seconds)).isoformat()
                    self._last_outcome = "SKIPPED_INTERVAL"
                    self._last_skip_reason = f"Interval {self._interval_seconds}s not elapsed ({int(elapsed)}s)"
                    return {
                        "status": "SKIPPED_INTERVAL",
                        "reason": self._last_skip_reason,
                        "next_eligible_at": next_eligible,
                    }

            self._last_attempt_at = now
            in_session, session_reason = is_mcx_session_timestamp(now)
            if not force and not in_session:
                self._last_outcome = "SKIPPED_SESSION_CLOSED"
                self._last_skip_reason = session_reason
                return {"status": "SKIPPED_SESSION_CLOSED", "reason": session_reason}

            spec = get_contract_spec(instrument)
            try:
                sec_id, can_sym = _resolve_verified_security_id(self._db, spec.root, timeframe, security_id)
            except ValueError as exc:
                msg = str(exc)
                code = "CONTRACT_AMBIGUOUS" if "CONTRACT_AMBIGUOUS" in msg else "CONTRACT_ERROR"
                self._last_error = msg
                self._last_outcome = code
                self._last_skip_reason = code
                return {"status": code, "reason": msg}

            self._selected_security_id = sec_id
            self._selected_canonical_symbol = can_sym

            candles = self._backfill.load_latest_candles(
                instrument=spec.root,
                timeframe=timeframe,
                limit=120,
                security_id=sec_id,
            )
            if any(c.security_id != sec_id for c in candles):
                self._last_error = f"Mixed contract candles detected for expected security_id={sec_id}"
                self._last_outcome = "CONTRACT_CONTAMINATION"
                self._last_skip_reason = "CONTRACT_CONTAMINATION"
                return {"status": "CONTRACT_CONTAMINATION", "reason": self._last_error}

            if len(candles) < 35:
                self._last_error = "INSUFFICIENT_CANDLES"
                self._last_outcome = "INSUFFICIENT_CANDLES"
                self._last_skip_reason = "INSUFFICIENT_CANDLES"
                return {
                    "status": "INSUFFICIENT_CANDLES",
                    "reason": "Insufficient closed candles (<35)",
                    "security_id": sec_id,
                    "canonical_symbol": can_sym,
                }

            latest = candles[-1]
            rg = analyze_regimes(candles, instrument=spec.root, timeframe=timeframe)
            cur_rg = (rg.get("current") or {}).get("regime", "UNKNOWN_OR_INSUFFICIENT_DATA")
            fv = compute_features(candles, symbol=spec.root)
            ema9 = fv.values.get("ema_9")
            ema20 = fv.values.get("ema_20")
            slope = fv.values.get("ema_slope_20")

            direction = "NO_TRADE"
            reason: str | None = None
            if cur_rg == "UNKNOWN_OR_INSUFFICIENT_DATA" or ema9 is None or ema20 is None or slope is None:
                reason = "MISSING_FEATURES_OR_UNKNOWN_REGIME"
            elif ema9 > ema20 and slope > 0:
                direction = "BUY"
            elif ema9 < ema20 and slope < 0:
                direction = "SELL"
            else:
                reason = "NO_DIRECTIONAL_ALIGNMENT"

            res = record_idempotent_shadow_decision(
                self._db,
                instrument=spec.root,
                timeframe=timeframe,
                security_id=sec_id,
                regime=cur_rg,
                direction=direction,
                entry_price=latest.close if direction in ("BUY", "SELL") else None,
                feature_cutoff_at=latest.timestamp,
                strategy_id="trend_follower",
                policy_version="shadow-observer-v1",
                no_trade_reason=reason,
                risk_verdict="SHADOW_ONLY",
                require_verified_contract=True,
            )
            if not res.get("deduplicated"):
                self._observed_count += 1
                if direction == "NO_TRADE":
                    self._abstained_count += 1
            self._last_observed_at = now
            self._last_error = None
            self._last_skip_reason = None
            self._last_outcome = str(res.get("status", "RECORDED"))
            return {
                **res,
                "canonical_symbol": can_sym,
                "feature_cutoff_at": latest.timestamp.isoformat(),
            }
        except Exception as exc:
            sanitized = f"{type(exc).__name__}: {str(exc)[:200]}"
            logger.warning("ProspectiveShadowObserver error for %s %s: %s", instrument, timeframe, sanitized)
            self._last_error = sanitized
            self._last_outcome = "ERROR"
            self._last_skip_reason = "TRANSIENT_ERROR"
            return {"status": "ERROR", "reason": sanitized}
        finally:
            self._lock.release()
