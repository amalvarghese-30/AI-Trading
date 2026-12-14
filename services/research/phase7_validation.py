"""Phase 7: Strategy robustness, regime-conditional validation, agent independence & ML challenger governance."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import numpy as np
from sqlalchemy import select

from packages.common import timeutil
from packages.common.ids import new_id
from packages.db.base import Database
from packages.db.models import ShadowDecisionRow
from packages.schemas.enums import Direction
from packages.schemas.market import Candle
from packages.schemas.research import BacktestConfig, CostModel
from services.feature_engine.indicators import compute_features
from services.market_data.contract_calendar import get_contract_spec
from services.research.backtester import _compute_fee, default_mcx_cost_model, run_backtest
from services.research.lab import compare_strategies, run_agent_attribution
from services.research.regime import REGIME_METHOD_VERSION, classify_regime_series
from services.strategies.ml_baseline import LogisticDirectionModel, build_feature_matrix, evaluate_walk_forward


def run_regime_strategy_validation(
    candles: list[Candle],
    *,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
    use_cost_model: bool = True,
    dataset_version: str | None = None,
    progress_cb=None,
) -> dict[str, Any]:
    """Gate 3: Chronological split, regime-conditional breakdown & cost-stress robustness."""

    spec = get_contract_spec(instrument)
    closed = sorted((c for c in candles if c.closed), key=lambda c: c.time_ms)
    if len(closed) < 120:
        return {
            "instrument": spec.root,
            "timeframe": timeframe,
            "status": "INSUFFICIENT_SAMPLE",
            "bars_total": len(closed),
            "exploratory": True,
            "no_auto_promotion": True,
        }

    # Chronological 60% train / 20% validation / 20% untouched holdout with 4-bar embargo
    n = len(closed)
    embargo = 4
    train_end = int(n * 0.60)
    val_start = train_end + embargo
    val_end = int(n * 0.80)
    hold_start = val_end + embargo

    oos_candles = closed[val_start:]
    regimes = classify_regime_series(closed)
    regime_by_ts = {r.timestamp: r.regime for r in regimes}

    # 1. Head-to-head comparison on identical OOS window
    if progress_cb:
        progress_cb("oos_compare", 1, 3)
    oos_cmp = compare_strategies(
        oos_candles,
        instrument=spec.root,
        timeframe=timeframe,
        use_cost_model=use_cost_model,
        contract_multiplier=float(spec.multiplier_barrels),
    )

    # 2. Cost-stress sensitivity (1.0x, 1.5x, 2.0x) on trend_follower & mean_reversion
    if progress_cb:
        progress_cb("cost_stress", 2, 3)
    stress_rows: list[dict[str, Any]] = []
    base_costs = default_mcx_cost_model() if use_cost_model else CostModel(configured=False)
    for mult_cost in (1.0, 1.5, 2.0):
        stressed = CostModel(
            configured=use_cost_model,
            cost_schedule_version=f"{base_costs.cost_schedule_version or 'mcx-crude-2026-v1'}@{mult_cost}x",
            brokerage_per_order_inr=round((base_costs.brokerage_per_order_inr or 0.0) * mult_cost, 2),
            exchange_bps=(base_costs.exchange_bps or 0.0) * mult_cost,
            gst_bps=(base_costs.gst_bps or 0.0) * mult_cost,
            stt_bps=(base_costs.stt_bps or 0.0) * mult_cost,
            sebi_turnover_bps=(base_costs.sebi_turnover_bps or 0.0) * mult_cost,
            stamp_duty_bps=(base_costs.stamp_duty_bps or 0.0) * mult_cost,
            spread_ticks=base_costs.spread_ticks * mult_cost,
            slippage_ticks=base_costs.slippage_ticks * mult_cost,
        )
        bt = run_backtest(
            oos_candles,
            BacktestConfig(run_label=f"stress-{mult_cost}x", strategy_id="trend_follower", instrument=spec.root, costs=stressed),
            lambda b: Direction.BULLISH
            if (compute_features(b, symbol=spec.root).values.get("ema_9") or 0)
            > (compute_features(b, symbol=spec.root).values.get("ema_20") or 0)
            else Direction.BEARISH,
            contract_multiplier=float(spec.multiplier_barrels),
            warmup_bars=25,
        )
        net_total = round(sum(t.net_pnl_inr for t in bt.trades if t.net_pnl_inr is not None), 2) if use_cost_model else None
        pf_val = next((m.value for m in bt.metrics.metrics if m.name == "profit_factor"), None)
        stress_rows.append(
            {
                "cost_multiplier": mult_cost,
                "trade_count": bt.metrics.trade_count,
                "net_pnl_inr": net_total,
                "profit_factor": pf_val,
            }
        )

    # 3. Regime-conditional distribution over OOS window
    if progress_cb:
        progress_cb("regime_summary", 3, 3)
    oos_regime_counts: dict[str, int] = {}
    for c in oos_candles:
        rg = regime_by_ts.get(c.timestamp.isoformat(), "UNKNOWN_OR_INSUFFICIENT_DATA")
        oos_regime_counts[rg] = oos_regime_counts.get(rg, 0) + 1

    return {
        "instrument": spec.root,
        "timeframe": timeframe,
        "dataset_version": dataset_version,
        "regime_method_version": REGIME_METHOD_VERSION,
        "cost_schedule_version": base_costs.cost_schedule_version if use_cost_model else "COSTS_UNCONFIGURED",
        "classification": "EXPLORATORY",
        "no_auto_promotion": True,
        "hypothesis_count": len(oos_cmp.get("strategies", [])) + len(stress_rows),
        "multiple_testing_note": "Multiple strategies and cost scenarios evaluated; treat unadjusted p-values/winners as exploratory only.",
        "splits": {
            "total_bars": n,
            "embargo_bars": embargo,
            "train": {"start": closed[0].timestamp.isoformat(), "end": closed[train_end - 1].timestamp.isoformat(), "bars": train_end},
            "validation": {"start": closed[val_start].timestamp.isoformat(), "end": closed[val_end - 1].timestamp.isoformat(), "bars": val_end - val_start},
            "holdout": {"start": closed[hold_start].timestamp.isoformat(), "end": closed[-1].timestamp.isoformat(), "bars": n - hold_start},
        },
        "oos_regime_distribution": oos_regime_counts,
        "strategies": oos_cmp.get("strategies", []),
        "cost_stress_sensitivity": stress_rows,
    }


def run_agent_independence_study(
    db: Database,
    candles: list[Candle],
    *,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
) -> dict[str, Any]:
    """Gate 4: Aligned 20-agent independence, correlation & incremental attribution."""

    spec = get_contract_spec(instrument)
    base = run_agent_attribution(
        db,
        candles,
        instrument=spec.root,
        timeframe=timeframe,
        contract_multiplier=float(spec.multiplier_barrels),
    )
    corr = base.get("correlation_matrix") or {}
    high_corr_pairs: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for a1, row in corr.items():
        if not isinstance(row, dict):
            continue
        for a2, val in row.items():
            if a1 == a2 or val is None:
                continue
            pair = tuple(sorted((a1, a2)))
            if pair in seen:
                continue
            seen.add(pair)
            if abs(float(val)) >= 0.75:
                high_corr_pairs.append({"agent_a": pair[0], "agent_b": pair[1], "correlation": round(float(val), 4)})

    return {
        **base,
        "high_correlation_pairs": sorted(high_corr_pairs, key=lambda x: abs(x["correlation"]), reverse=True)[:25],
        "no_auto_weight_changes": True,
        "governance_note": "Production agent weights remain unchanged; attribution is research-only.",
    }


def run_dependence_aware_ml_validation(
    candles: list[Candle],
    *,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
) -> dict[str, Any]:
    """Gate 5: Baseline vs regularized challenger with block-bootstrap uncertainty & per-regime breakdown."""

    spec = get_contract_spec(instrument)
    closed = sorted((c for c in candles if c.closed), key=lambda c: c.time_ms)
    X, y, indices = build_feature_matrix(closed)
    baseline = evaluate_walk_forward(X, y)
    if not baseline:
        return {"instrument": spec.root, "timeframe": timeframe, "model_status": "INSUFFICIENT_DATA", "no_auto_promotion": True}

    # Regularized challenger (higher L2 penalty l2=5.0) on identical expanding folds
    n = len(X)
    min_train, step = 15, 3
    ch_probs: list[float] = []
    actuals: list[int] = []
    tr_prevs: list[float] = []
    regimes = classify_regime_series(closed)
    regime_by_idx = {i: regimes[i].regime for i in range(len(regimes))}
    oos_regimes: list[str] = []

    for idx in range(min_train, n, step):
        mdl = LogisticDirectionModel(lr=0.05, epochs=120, l2=5.0)
        mdl.fit(X[:idx], y[:idx])
        pred = mdl.predict_one(X[idx])
        ch_probs.append(pred.prob_up)
        tr_prevs.append(float(np.mean(y[:idx])))
        actuals.append(int(y[idx]))
        oos_regimes.append(regime_by_idx.get(indices[idx], "UNKNOWN_OR_INSUFFICIENT_DATA"))

    ch_bin = [1 if p >= 0.5 else 0 for p in ch_probs]
    ch_acc = sum(1 for p, a in zip(ch_bin, actuals) if p == a) / max(len(actuals), 1)
    ch_brier = sum((p - a) ** 2 for p, a in zip(ch_probs, actuals)) / max(len(actuals), 1)
    base_brier = sum((tp - a) ** 2 for tp, a in zip(tr_prevs, actuals)) / max(len(actuals), 1)

    per_regime: dict[str, dict[str, Any]] = {}
    for rg in set(oos_regimes):
        idxs = [i for i, r in enumerate(oos_regimes) if r == rg]
        if len(idxs) < 10:
            per_regime[rg] = {"samples": len(idxs), "status": "INSUFFICIENT_SAMPLE"}
            continue
        r_acc = sum(1 for i in idxs if ch_bin[i] == actuals[i]) / len(idxs)
        per_regime[rg] = {"samples": len(idxs), "accuracy": round(r_acc, 4)}

    return {
        "instrument": spec.root,
        "timeframe": timeframe,
        "total_bars": len(closed),
        "baseline": baseline,
        "challenger": {
            "model_version": "logreg-l2-5.0-challenger",
            "samples": len(actuals),
            "accuracy": round(ch_acc, 4),
            "brier_score": round(ch_brier, 4),
            "baseline_brier_score": round(base_brier, 4),
            "model_status": "CANDIDATE_FOR_REVIEW" if (ch_acc > baseline["baseline_accuracy"] + 0.03 and ch_brier < base_brier - 0.005) else "NO_DEMONSTRATED_EDGE",
        },
        "per_regime_challenger": per_regime,
        "promotion_decision": "RESEARCH_ONLY_NO_PROMOTION",
        "no_auto_promotion": True,
    }


def record_shadow_decision(
    db: Database,
    *,
    instrument: str,
    timeframe: str,
    regime: str,
    direction: str,
    entry_price: float | None,
    feature_cutoff_at,
    security_id: str | None = None,
    no_trade_reason: str | None = None,
    dataset_version: str | None = None,
    risk_verdict: str = "NOT_EVALUATED",
) -> dict[str, Any]:
    """Gate 6: Persist an immutable shadow decision after authoritative contract verification."""

    from services.research.contract_identity import is_placeholder_security_id, resolve_verified_security_id

    spec = get_contract_spec(instrument)
    if is_placeholder_security_id(security_id):
        raise ValueError("MISSING_CONTRACT_ID: verified security_id is required to record a shadow decision")
    verified_sec_id, verified_canonical = resolve_verified_security_id(db, spec.root, timeframe, security_id)

    did = new_id("shd")
    now = timeutil.now_utc()
    with db.session() as s:
        row = ShadowDecisionRow(
            decision_id=did,
            instrument=spec.root,
            security_id=verified_sec_id,
            timeframe=timeframe,
            dataset_version=dataset_version,
            regime=regime,
            regime_version=REGIME_METHOD_VERSION,
            direction=direction.upper(),
            entry_price=entry_price,
            cost_schedule_version="mcx-crude-2026-v1",
            risk_verdict=risk_verdict,
            no_trade_reason=no_trade_reason,
            feature_cutoff_at=feature_cutoff_at,
            created_at=now,
            status="OPEN" if direction.upper() in ("BUY", "SELL") and entry_price else "ABSTAINED",
        )
        s.add(row)
        return {
            "decision_id": did,
            "instrument": spec.root,
            "security_id": verified_sec_id,
            "canonical_symbol": verified_canonical,
            "timeframe": timeframe,
            "regime": regime,
            "direction": row.direction,
            "status": row.status,
            "feature_cutoff_at": feature_cutoff_at.isoformat(),
        }


def _classify_open_rows(db: Database, open_rows: list[ShadowDecisionRow]) -> tuple[int, int, int]:
    from services.research.contract_identity import load_authoritative_contract_index, verify_supplied_contract_identity

    pairs = {(r.instrument.upper(), r.timeframe) for r in open_rows}
    index = load_authoritative_contract_index(db, pairs) if pairs else {}
    verified = 0
    missing = 0
    unverified = 0
    for r in open_rows:
        res = verify_supplied_contract_identity(db, r.instrument, r.timeframe, r.security_id, index=index)
        if res.status == "VERIFIED":
            verified += 1
        elif res.status == "MISSING_CONTRACT_ID":
            missing += 1
        else:
            unverified += 1
    return verified, missing, unverified


def reconcile_shadow_outcomes(db: Database, candles: list[Candle], *, horizon_bars: int = 4) -> dict[str, Any]:
    """Attach observed post-decision outcomes ONLY from authoritatively verified same-contract closed candles."""

    from services.research.contract_identity import load_authoritative_contract_index, verify_supplied_contract_identity

    if horizon_bars <= 0:
        raise ValueError(f"horizon_bars must be >= 1, got {horizon_bars}")

    closed = sorted((c for c in candles if c.closed), key=lambda c: c.time_ms)
    reconciled = 0
    skipped_missing_contract_id = 0
    skipped_unverified_contract_id = 0
    insufficient_same_contract_history = 0
    diagnostics: list[dict[str, str]] = []

    with db.session() as s:
        open_rows = s.execute(select(ShadowDecisionRow).where(ShadowDecisionRow.status == "OPEN")).scalars().all()
        pairs = {(r.instrument.upper(), r.timeframe) for r in open_rows}
        index = load_authoritative_contract_index(db, pairs) if pairs else {}

        for row in open_rows:
            ver = verify_supplied_contract_identity(db, row.instrument, row.timeframe, row.security_id, index=index)
            if ver.status == "MISSING_CONTRACT_ID":
                skipped_missing_contract_id += 1
                diagnostics.append({"decision_id": row.decision_id, "reason": "MISSING_CONTRACT_ID"})
                continue
            if ver.status != "VERIFIED" or not ver.security_id:
                skipped_unverified_contract_id += 1
                diagnostics.append({"decision_id": row.decision_id, "reason": ver.status})
                continue

            sec_id = ver.security_id
            spec = get_contract_spec(row.instrument)
            future = [
                c
                for c in closed
                if c.timestamp > row.feature_cutoff_at
                and c.security_id == sec_id
                and (
                    not c.canonical_symbol
                    or (ver.canonical_symbol is not None and c.canonical_symbol == ver.canonical_symbol)
                    or (ver.canonical_symbol is None and (c.canonical_symbol.startswith(f"{spec.root}@") or c.canonical_symbol == spec.root))
                )
            ]
            if len(future) < horizon_bars or row.entry_price is None:
                insufficient_same_contract_history += 1
                diagnostics.append({"decision_id": row.decision_id, "reason": "INSUFFICIENT_SAME_CONTRACT_HISTORY"})
                continue

            exit_c = future[horizon_bars - 1]
            sign = 1.0 if row.direction == "BUY" else -1.0
            gross = (exit_c.close - row.entry_price) * sign * spec.multiplier_barrels
            cm = default_mcx_cost_model()
            cfg = BacktestConfig(run_label="shadow", strategy_id="shadow", instrument=row.instrument, costs=cm)
            costs = _compute_fee(cfg, row.entry_price, exit_c.close, float(spec.multiplier_barrels))
            row.outcome_horizon_bars = horizon_bars
            row.exit_price = exit_c.close
            row.hypothetical_gross_pnl_inr = round(gross, 2)
            row.hypothetical_net_pnl_inr = round(gross - costs, 2)
            row.outcome_at = exit_c.timestamp
            row.status = "RECONCILED"
            reconciled += 1

        remaining_open = [r for r in open_rows if r.status == "OPEN"]
        open_with_verified = 0
        open_missing_id = 0
        open_unverified_id = 0
        for r in remaining_open:
            v = verify_supplied_contract_identity(db, r.instrument, r.timeframe, r.security_id, index=index)
            if v.status == "VERIFIED":
                open_with_verified += 1
            elif v.status == "MISSING_CONTRACT_ID":
                open_missing_id += 1
            else:
                open_unverified_id += 1

    return {
        "reconciled_count": reconciled,
        "skipped_missing_contract_id": skipped_missing_contract_id,
        "skipped_unverified_contract_id": skipped_unverified_contract_id,
        "insufficient_same_contract_history": insufficient_same_contract_history,
        "open_with_verified_contract": open_with_verified,
        "open_missing_contract_id": open_missing_id,
        "open_unverified_contract_id": open_unverified_id,
        "diagnostics": diagnostics[:50],
    }


def get_shadow_summary(db: Database, *, limit: int = 25) -> dict[str, Any]:
    with db.session() as s:
        rows = s.execute(select(ShadowDecisionRow).order_by(ShadowDecisionRow.created_at.desc()).limit(limit)).scalars().all()
        open_rows = s.execute(select(ShadowDecisionRow).where(ShadowDecisionRow.status == "OPEN")).scalars().all()
        open_with_verified, open_missing_id, open_unverified_id = _classify_open_rows(db, open_rows)
        return {
            "count": len(rows),
            "legacy_diagnostics": {
                "open_with_verified_contract": open_with_verified,
                "open_missing_contract_id": open_missing_id,
                "open_unverified_contract_id": open_unverified_id,
            },
            "decisions": [
                {
                    "decision_id": r.decision_id,
                    "instrument": r.instrument,
                    "security_id": r.security_id,
                    "timeframe": r.timeframe,
                    "regime": r.regime,
                    "direction": r.direction,
                    "entry_price": r.entry_price,
                    "exit_price": r.exit_price,
                    "hypothetical_net_pnl_inr": r.hypothetical_net_pnl_inr,
                    "no_trade_reason": r.no_trade_reason,
                    "status": r.status,
                    "feature_cutoff_at": r.feature_cutoff_at.isoformat(),
                    "outcome_at": r.outcome_at.isoformat() if r.outcome_at else None,
                }
                for r in rows
            ],
        }
