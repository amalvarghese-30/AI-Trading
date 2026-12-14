"""Phase 4 Historical Intelligence & Strategy Research Lab services.

Provides:
- Reproducible point-in-time dataset versioning
- 20-agent historical performance, correlation matrix, and leave-one-out attribution
- Unified strategy comparison under identical MCX cost schedules
- Options snapshot persistence and news market-reaction event study
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import timedelta

import numpy as np
from sqlalchemy import desc, func, select

from packages.common import timeutil
from packages.common.ids import new_id
from packages.db.base import Database
from packages.db.models import (
    AgentAttributionRunRow,
    DatasetVersionRow,
    NewsEventRow,
    NewsMarketReactionRow,
    OptionsChainSnapshotRow,
    OptionsCollectionRunRow,
)
from packages.schemas.agents import AgentRunContext
from packages.schemas.enums import DataStatus, Direction
from packages.schemas.market import Candle, OptionChain
from packages.schemas.news import NewsEvent
from packages.schemas.research import BacktestConfig, CostModel
from services.feature_engine.indicators import compute_features
from services.research.backtester import default_mcx_cost_model, run_backtest
from services.strategies.ml_baseline import LogisticDirectionModel, build_feature_matrix
from services.trader_agents.consensus import AgentRunManager


def build_versioned_dataset(
    db: Database,
    candles: list[Candle],
    *,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
    feature_version: str = "fe-v1",
) -> dict:
    """Build and persist a deterministic point-in-time feature dataset version."""

    closed = sorted((c for c in candles if c.closed), key=lambda c: c.time_ms)
    data_hash = hashlib.sha256(json.dumps([c.time_ms for c in closed]).encode("utf-8")).hexdigest()[:16]
    ds_id = new_id("ds")
    start_at = closed[0].timestamp if closed else None
    end_at = closed[-1].timestamp if closed else None
    row_count = max(0, len(closed) - 30)
    meta = {
        "dataset_id": ds_id,
        "instrument": instrument.upper(),
        "timeframe": timeframe,
        "feature_version": feature_version,
        "total_candles": len(closed),
        "row_count": row_count,
        "start_at": start_at.isoformat() if start_at else None,
        "end_at": end_at.isoformat() if end_at else None,
        "data_hash": data_hash,
        "insufficient_data_warning": len(closed) < 2000,
    }
    with db.session() as s:
        s.add(
            DatasetVersionRow(
                dataset_id=ds_id,
                instrument=instrument.upper(),
                timeframe=timeframe,
                feature_version=feature_version,
                row_count=row_count,
                start_at=start_at,
                end_at=end_at,
                data_hash=data_hash,
                payload=meta,
            )
        )
    return meta


def run_agent_attribution(
    db: Database | None,
    candles: list[Candle],
    *,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
    dataset_id: str | None = None,
    contract_multiplier: float = 100.0,
) -> dict:
    """Evaluate all 20 agents, correlations, and leave-one-out ensemble attribution."""

    closed = sorted((c for c in candles if c.closed), key=lambda c: c.time_ms)
    mgr = AgentRunManager()
    slugs = [p.spec.slug for p in mgr._personas]
    if len(closed) < 45:
        return {
            "run_id": new_id("attr"),
            "instrument": instrument.upper(),
            "timeframe": timeframe,
            "sample_size": 0,
            "warning": f"Insufficient closed bars ({len(closed)} < 45) for agent attribution.",
            "agents": [],
            "correlations": [],
            "leave_one_out": [],
        }

    # Precompute per-bar agent outputs strictly point-in-time
    per_bar_outputs: list[list] = []
    next_bar_pts: list[float] = []
    regimes: list[str] = []
    for i in range(40, len(closed) - 1):
        fv = compute_features(closed[: i + 1], symbol=instrument)
        num = {k: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None for k, v in fv.values.items()}
        ctx = AgentRunContext(
            as_of=closed[i].timestamp,
            instrument=instrument.upper(),
            canonical_symbol=f"{instrument.upper()}@HIST",
            security_id="HIST",
            expiry="2099-12-31",
            lot_size=1,
            contract_size_barrels=int(contract_multiplier),
            tick_size=1.0,
            market_snapshot_id=f"hist_{closed[i].time_ms}",
            market_data_status=DataStatus.LIVE,
            features=num,
            market_regime=fv.regime.value,
        )
        outs, _ = mgr.run_all(ctx)
        per_bar_outputs.append(outs)
        next_bar_pts.append(closed[i + 1].close - closed[i].close)
        regimes.append(fv.regime.value)

    n = len(per_bar_outputs)
    agent_stats: list[dict] = []
    dir_series: dict[str, list[float]] = {sl: [] for sl in slugs}

    for idx, spec in enumerate(mgr.specs):
        sl = spec.slug
        bull = bear = neut = abst = hits = 0
        pnls: list[float] = []
        for b in range(n):
            out = per_bar_outputs[b][idx]
            d = out.signal.direction if out.signal else Direction.NEUTRAL
            val = 1.0 if d == Direction.BULLISH else (-1.0 if d == Direction.BEARISH else 0.0)
            dir_series[sl].append(val)
            if out.status.value != "OK":
                abst += 1
            elif d == Direction.BULLISH:
                bull += 1
                pnl = next_bar_pts[b] * contract_multiplier
                pnls.append(pnl)
                if next_bar_pts[b] > 0:
                    hits += 1
            elif d == Direction.BEARISH:
                bear += 1
                pnl = -next_bar_pts[b] * contract_multiplier
                pnls.append(pnl)
                if next_bar_pts[b] < 0:
                    hits += 1
            else:
                neut += 1
        active = bull + bear
        acc = round(hits / active, 4) if active > 0 else None
        exp = round(sum(pnls) / active, 2) if active > 0 else 0.0
        gp = sum(p for p in pnls if p > 0)
        gl = abs(sum(p for p in pnls if p < 0))
        pf = round(gp / gl, 3) if gl > 0 else None
        agent_stats.append(
            {
                "agent_id": spec.agent_id,
                "slug": sl,
                "name": spec.name,
                "weight": mgr._weights.get(sl, 1.0),
                "total_bars": n,
                "bullish": bull,
                "bearish": bear,
                "neutral": neut,
                "abstained": abst,
                "directional_accuracy": acc,
                "gross_expectancy_inr": exp,
                "profit_factor": pf,
            }
        )

    # Pearson correlation matrix across active agents
    active_slugs = [sl for sl in slugs if np.std(dir_series[sl]) > 0]
    corrs: list[dict] = []
    for i in range(len(active_slugs)):
        for j in range(i + 1, len(active_slugs)):
            r = float(np.corrcoef(dir_series[active_slugs[i]], dir_series[active_slugs[j]])[0, 1])
            corrs.append({"a": active_slugs[i], "b": active_slugs[j], "pearson_r": round(r, 4)})

    # Leave-one-agent-out ensemble attribution
    def _ensemble_pnl(exclude_idx: int | None) -> tuple[float, int, list[Direction]]:
        tot = 0.0
        trades = 0
        dirs: list[Direction] = []
        for b in range(n):
            bw = b_neg = w_sum = 0.0
            for idx, spec in enumerate(mgr.specs):
                if idx == exclude_idx:
                    continue
                out = per_bar_outputs[b][idx]
                if out.status.value != "OK" or out.signal is None:
                    continue
                w = mgr._weights.get(spec.slug, 1.0)
                st = abs(float(out.signal.model_score or 0.5))
                if out.signal.direction == Direction.BULLISH:
                    bw += w * st
                    w_sum += w
                elif out.signal.direction == Direction.BEARISH:
                    b_neg += w * st
                    w_sum += w
                else:
                    w_sum += w
            score = (bw - b_neg) / max(w_sum, 1e-9)
            if score >= 0.05:
                d = Direction.BULLISH
                tot += next_bar_pts[b] * contract_multiplier
                trades += 1
            elif score <= -0.05:
                d = Direction.BEARISH
                tot -= next_bar_pts[b] * contract_multiplier
                trades += 1
            else:
                d = Direction.NO_TRADE
            dirs.append(d)
        return round(tot, 2), trades, dirs

    base_pnl, base_trades, base_dirs = _ensemble_pnl(None)
    loo: list[dict] = []
    for idx, spec in enumerate(mgr.specs):
        p_wo, t_wo, d_wo = _ensemble_pnl(idx)
        inc = round(base_pnl - p_wo, 2)
        changed = sum(1 for a, b in zip(base_dirs, d_wo) if a != b)
        if base_trades < 10:
            cls = "INSUFFICIENT_OBSERVATIONS"
        elif inc > 500:
            cls = "POSITIVE_CONTRIBUTOR"
        elif inc < -500:
            cls = "NEGATIVE_CONTRIBUTOR"
        elif changed == 0:
            cls = "REDUNDANT_CONTRIBUTOR"
        else:
            cls = "NEUTRAL_CONTRIBUTOR"
        loo.append(
            {
                "agent_id": spec.agent_id,
                "slug": spec.slug,
                "incremental_pnl_inr": inc,
                "changed_decisions": changed,
                "classification": cls,
            }
        )

    run_id = new_id("attr")
    result = {
        "run_id": run_id,
        "dataset_id": dataset_id,
        "instrument": instrument.upper(),
        "timeframe": timeframe,
        "sample_size": n,
        "baseline_ensemble_pnl_inr": base_pnl,
        "baseline_ensemble_trades": base_trades,
        "agents": agent_stats,
        "correlations": corrs,
        "leave_one_out": loo,
    }
    if db is not None:
        with db.session() as s:
            s.add(
                AgentAttributionRunRow(
                    run_id=run_id,
                    dataset_id=dataset_id,
                    instrument=instrument.upper(),
                    timeframe=timeframe,
                    sample_size=n,
                    payload=result,
                )
            )
    return result


def compare_strategies(
    candles: list[Candle],
    *,
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
    use_cost_model: bool = True,
    contract_multiplier: float = 100.0,
    progress_cb=None,
) -> dict:
    """Compare implemented strategies under identical dataset, execution, and cost schedule."""

    closed = sorted((c for c in candles if c.closed), key=lambda c: c.time_ms)
    costs = default_mcx_cost_model() if use_cost_model else CostModel(configured=False)
    if len(closed) < 40:
        return {"instrument": instrument, "timeframe": timeframe, "warning": "Insufficient bars (<40)", "strategies": []}

    def _feat_sig(fn):
        def _wrap(bars):
            fv = compute_features(bars, symbol=instrument)
            return fn(fv.values, bars)
        return _wrap

    strategies = {
        "momentum_1bar": lambda _v, b: Direction.BULLISH if b[-1].close > b[-2].close else Direction.BEARISH,
        "trend_follower": lambda v, _b: Direction.BULLISH if (v.get("ema_9") or 0) > (v.get("ema_20") or 0) and (v.get("ema_slope_20") or 0) > 0 else (Direction.BEARISH if (v.get("ema_9") or 0) < (v.get("ema_20") or 0) and (v.get("ema_slope_20") or 0) < 0 else Direction.NEUTRAL),
        "mean_reversion": lambda v, _b: Direction.BULLISH if (v.get("price_vs_ema20_atr") or 0) <= -1.8 else (Direction.BEARISH if (v.get("price_vs_ema20_atr") or 0) >= 1.8 else Direction.NEUTRAL),
        "breakout": lambda v, _b: Direction.BULLISH if (v.get("ret_5") or 0) > 0.004 and (v.get("volume_zscore_20") or 0) > 1.2 else (Direction.BEARISH if (v.get("ret_5") or 0) < -0.004 and (v.get("volume_zscore_20") or 0) > 1.2 else Direction.NEUTRAL),
        "rsi_momentum": lambda v, _b: Direction.BULLISH if (v.get("rsi_14") or 50) > 58 else (Direction.BEARISH if (v.get("rsi_14") or 50) < 42 else Direction.NEUTRAL),
        "ema_macd_trend": lambda v, _b: Direction.BULLISH if (v.get("macd_hist") or 0) > 0 else (Direction.BEARISH if (v.get("macd_hist") or 0) < 0 else Direction.NEUTRAL),
        "vwap_session": lambda v, _b: Direction.BULLISH if (v.get("price_vs_vwap_atr") or 0) > 0.3 else (Direction.BEARISH if (v.get("price_vs_vwap_atr") or 0) < -0.3 else Direction.NEUTRAL),
        "buy_and_hold": lambda _v, _b: Direction.BULLISH,
    }

    rows: list[dict] = []
    for s_idx, (name, fn) in enumerate(strategies.items()):
        if progress_cb is not None:
            progress_cb(name, s_idx, len(strategies))
        bt = run_backtest(
            closed,
            BacktestConfig(run_label=f"cmp-{name}", strategy_id=name, instrument=instrument, costs=costs, data_source_label="historical_db"),
            _feat_sig(fn),
            contract_multiplier=contract_multiplier,
            warmup_bars=25,
        )
        net_v = bt.metrics.metrics[0].value
        wr_v = bt.metrics.metrics[1].value
        dd_v = bt.metrics.metrics[2].value
        tot_costs = round(sum((t.costs_inr or 0.0) for t in bt.trades), 2)
        tot_gross = round(sum((t.gross_pnl_inr or 0.0) for t in bt.trades), 2)
        gp = sum((t.net_pnl_inr or 0.0) for t in bt.trades if (t.net_pnl_inr or 0.0) > 0)
        gl = abs(sum((t.net_pnl_inr or 0.0) for t in bt.trades if (t.net_pnl_inr or 0.0) < 0))
        pf = round(gp / gl, 3) if gl > 0 else None
        exp = round((net_v / bt.metrics.trade_count), 2) if (net_v is not None and bt.metrics.trade_count > 0) else None
        tc = bt.metrics.trade_count
        adequacy = "INSUFFICIENT_SAMPLE" if tc < 10 else ("EXPLORATORY_ONLY" if tc < 30 else "EVALUATION_ELIGIBLE")
        if not costs.configured:
            adequacy = "COSTS_UNCONFIGURED"
        rows.append(
            {
                "strategy_id": name,
                "trade_count": tc,
                "sample_adequacy": adequacy,
                "gross_pnl_inr": tot_gross,
                "total_costs_inr": tot_costs,
                "net_pnl_inr": net_v if costs.configured else None,
                "win_rate": wr_v,
                "profit_factor": pf,
                "expectancy_inr": exp if costs.configured else None,
                "max_drawdown_inr": dd_v,
                "cost_schedule_version": costs.cost_schedule_version,
            }
        )
    return {
        "instrument": instrument.upper(),
        "timeframe": timeframe,
        "bars_evaluated": len(closed),
        "cost_model_configured": costs.configured,
        "cost_schedule_version": costs.cost_schedule_version,
        "strategies": rows,
    }


def save_options_snapshot(db: Database, chain: OptionChain) -> str:
    """Persist a point-in-time options chain snapshot (no retroactive fabrication)."""

    snap_id = new_id("osnap")
    ce_atm = next((l for l in chain.legs if chain.atm_strike and l.strike_inr == chain.atm_strike and l.option_type.value == "CE"), None)
    pe_atm = next((l for l in chain.legs if chain.atm_strike and l.strike_inr == chain.atm_strike and l.option_type.value == "PE"), None)
    iv_skew = round((pe_atm.iv - ce_atm.iv), 4) if (ce_atm and pe_atm and ce_atm.iv is not None and pe_atm.iv is not None) else None
    with db.session() as s:
        s.add(
            OptionsChainSnapshotRow(
                snapshot_id=snap_id,
                root=chain.root.value,
                expiry=chain.expiry.isoformat(),
                underlying_ltp=chain.underlying_ltp,
                atm_strike=chain.atm_strike,
                pcr=chain.pcr,
                max_pain_strike=chain.max_pain_strike,
                total_call_oi=chain.total_call_oi,
                total_put_oi=chain.total_put_oi,
                iv_skew=iv_skew,
                data_status=chain.data_status.value,
                legs_payload=[l.model_dump(mode="json") for l in chain.legs],
                captured_at=timeutil.now_utc(),
            )
        )
    return snap_id


def compute_news_market_reaction(db: Database | None, event: NewsEvent, candles: list[Candle], *, instrument: str = "CRUDEOIL") -> list[dict]:
    """Compute post-event price reaction across 15m, 1h, and 4h horizons without look-ahead."""

    ev_time = event.published_at or event.first_report_at or event.ingested_at
    closed = sorted((c for c in candles if c.closed), key=lambda c: c.time_ms)
    idx0 = next((i for i, c in enumerate(closed) if c.timestamp >= ev_time), None)
    if idx0 is None:
        return []
    p0 = closed[idx0].close
    out: list[dict] = []
    for label, delta in [("15m", timedelta(minutes=15)), ("1h", timedelta(hours=1)), ("4h", timedelta(hours=4))]:
        target_t = closed[idx0].timestamp + delta
        sub = [c for c in closed[idx0:] if c.timestamp <= target_t]
        if len(sub) < 2:
            continue
        p1 = sub[-1].close
        ret = round(((p1 - p0) / p0) * 100.0, 4)
        mfe = round(((max(c.high for c in sub) - p0) / p0) * 100.0, 4)
        mae = round(((min(c.low for c in sub) - p0) / p0) * 100.0, 4)
        rec = {
            "reaction_id": new_id("nmr"),
            "event_id": event.event_id,
            "instrument": instrument.upper(),
            "horizon": label,
            "initial_price": p0,
            "subsequent_price": p1,
            "return_pct": ret,
            "max_favorable_pct": mfe,
            "max_adverse_pct": mae,
        }
        out.append(rec)
        if db is not None:
            with db.session() as s:
                s.add(NewsMarketReactionRow(**rec))
    return out


class OptionsSnapshotCollector:
    """Session-aware, duplicate-guarded prospective MCX options snapshot collector."""

    def __init__(self, db: Database, market_port, *, enabled: bool = False, interval_seconds: int = 300) -> None:
        self._db = db
        self._market = market_port
        self._enabled = enabled
        self._interval_seconds = interval_seconds
        self._captured_count = 0
        self._last_captured_at: str | None = None
        self._last_error: str | None = None
        self._seen_buckets: set[str] = set()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self) -> None:
        self._enabled = True
        self._last_error = None

    def stop(self) -> None:
        self._enabled = False

    def status(self) -> dict:
        with self._db.session() as s:
            total_snaps = int(s.execute(select(func.count()).select_from(OptionsChainSnapshotRow)).scalar_one() or 0)
            last_ok = s.execute(
                select(OptionsCollectionRunRow)
                .where(OptionsCollectionRunRow.status == "SUCCEEDED")
                .order_by(desc(OptionsCollectionRunRow.attempted_at))
                .limit(1)
            ).scalar_one_or_none()
        last_ok_at = last_ok.attempted_at.isoformat() if last_ok else self._last_captured_at
        return {
            "enabled": self._enabled,
            "operational": total_snaps > 0 and last_ok_at is not None,
            "interval_seconds": self._interval_seconds,
            "captured_count": self._captured_count,
            "total_snapshots_stored": total_snaps,
            "last_captured_at": last_ok_at,
            "last_error": self._last_error,
        }

    async def collect_once(self, root: str = "CRUDEOIL", *, force: bool = False) -> dict | None:
        if not self._enabled and not force:
            return None
        now = timeutil.now_utc()
        ist = timeutil.to_ist(now)
        # MCX session: Mon-Fri 09:00-23:55 IST
        if not force and (ist.weekday() >= 5 or ist.hour < 9):
            return {"status": "SKIPPED_SESSION_CLOSED"}
        bucket = f"{root.upper()}:{now.strftime('%Y-%m-%dT%H:%M')}"
        if not force:
            if bucket in self._seen_buckets:
                return {"status": "DUPLICATE_SKIPPED"}
            with self._db.session() as s:
                existing = s.execute(
                    select(OptionsCollectionRunRow).where(OptionsCollectionRunRow.bucket_key == bucket)
                ).scalar_one_or_none()
                if existing:
                    self._seen_buckets.add(bucket)
                    return {"status": "DUPLICATE_SKIPPED"}
        try:
            ch = await self._market.options_chain(root)
            valid_legs = [l for l in ch.legs if l.strike_inr > 0]
            rejected = len(ch.legs) - len(valid_legs)
            if not valid_legs:
                self._last_error = "EMPTY_CHAIN"
                with self._db.session() as s:
                    s.add(
                        OptionsCollectionRunRow(
                            run_id=new_id("orun"),
                            root=root.upper(),
                            bucket_key=f"{bucket}:{new_id('e')}",
                            status="EMPTY_CHAIN",
                            legs_requested=len(ch.legs),
                            legs_validated=0,
                            legs_rejected=rejected,
                            source_provider=ch.provenance.provider,
                            error_message="Provider returned zero valid option legs",
                            attempted_at=now,
                        )
                    )
                return {"status": "EMPTY_CHAIN", "legs": 0}
            sid = save_options_snapshot(self._db, ch)
            self._seen_buckets.add(bucket)
            self._captured_count += 1
            self._last_captured_at = now.isoformat()
            self._last_error = None
            with self._db.session() as s:
                if force:
                    bucket_store = f"{bucket}:{new_id('f')}"
                else:
                    bucket_store = bucket
                s.add(
                    OptionsCollectionRunRow(
                        run_id=new_id("orun"),
                        root=ch.root.value,
                        bucket_key=bucket_store,
                        snapshot_id=sid,
                        status="SUCCEEDED",
                        legs_requested=len(ch.legs),
                        legs_validated=len(valid_legs),
                        legs_rejected=rejected,
                        source_provider=ch.provenance.provider,
                        attempted_at=now,
                    )
                )
            return {"snapshot_id": sid, "root": ch.root.value, "legs": len(valid_legs), "rejected": rejected, "data_status": ch.data_status.value}
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            with self._db.session() as s:
                s.add(
                    OptionsCollectionRunRow(
                        run_id=new_id("orun"),
                        root=root.upper(),
                        bucket_key=f"{bucket}:{new_id('err')}",
                        status="FAILED",
                        source_provider="mcx",
                        error_message=self._last_error[:500],
                        attempted_at=now,
                    )
                )
            return {"status": "FAILED", "error": self._last_error}


def build_daily_data_quality_report(
    db: Database,
    backfill,
    recorder,
    options_collector: OptionsSnapshotCollector,
    news_archive,
) -> dict:
    """Compile daily data-quality grade, coverage, and unresolved warnings."""

    cov = backfill.get_coverage()
    rec = recorder.status()
    opt = options_collector.status()
    with db.session() as s:
        opt_total = int(s.execute(select(func.count()).select_from(OptionsChainSnapshotRow)).scalar_one() or 0)
        news_persisted = int(s.execute(select(func.count()).select_from(NewsEventRow)).scalar_one() or 0)
        news_oldest = s.execute(select(func.min(NewsEventRow.ingested_at))).scalar_one_or_none()
        news_newest = s.execute(select(func.max(NewsEventRow.ingested_at))).scalar_one_or_none()
    news_in_mem = len(getattr(news_archive, "_events", {}))
    warnings: list[str] = []
    if not any(c.get("target_2000_met") for c in cov):
        warnings.append("15m CRUDEOIL history below initial 2,000-bar research milestone.")
    if rec.get("paused_reason"):
        warnings.append(f"TickRecorder paused: {rec['paused_reason']}")
    if opt.get("last_error"):
        warnings.append(f"OptionsCollector error: {opt['last_error']}")

    grade = "VERIFIED" if (cov and not warnings) else ("PARTIAL" if cov else "UNAVAILABLE")
    return {
        "generated_at": timeutil.now_utc().isoformat(),
        "quality_grade": grade,
        "candle_coverage": cov,
        "tick_recorder": rec,
        "options_collector": {**opt, "total_snapshots_stored": opt_total},
        "news_events_archived": news_persisted,
        "news_persisted_count": news_persisted,
        "news_in_memory_loaded_count": news_in_mem,
        "news_oldest_at": news_oldest.isoformat() if news_oldest else None,
        "news_newest_at": news_newest.isoformat() if news_newest else None,
        "warnings": warnings,
    }
