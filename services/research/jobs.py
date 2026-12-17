"""Durable asynchronous research job queue, lease manager, and worker executor."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update

from packages.common import timeutil
from packages.common.ids import new_id
from packages.db.base import Database
from packages.db.models import (
    MarketCandle,
    ResearchJobEventRow,
    ResearchJobRow,
    WorkerHeartbeatRow,
)
from packages.schemas.enums import Timeframe
from packages.schemas.market import Candle
from services.research.backtester import run_backtest
from services.research.lab import compare_strategies, run_agent_attribution
from services.strategies.ml_baseline import build_feature_matrix, evaluate_walk_forward
from services.strategies.simulation import run_bootstrap_time_machine

VALID_JOB_TYPES = frozenset({
    "strategy_compare",
    "walk_forward_backtest",
    "monte_carlo",
    "agent_attribution",
    "ml_evaluate",
    "regime_analysis",
    "regime_strategy_evaluation",
    "agent_independence_analysis",
    "ml_dependence_evaluation",
    "shadow_outcome_reconciliation",
    "continuous_series_build",
    "strategy_generalisation_evaluation",
    "regime_robustness_evaluation",
    "ml_generalisation_evaluation",
})
VALID_INSTRUMENTS = frozenset({"CRUDEOIL", "CRUDEOILM"})
VALID_TIMEFRAMES = frozenset({tf.value for tf in Timeframe})
ACTIVE_STATUSES = ("CLAIMED", "RUNNING", "CANCEL_REQUESTED")
TERMINAL_STATUSES = ("SUCCEEDED", "PARTIAL", "FAILED", "CANCELLED")
MAX_QUEUED_JOBS = 20
DEFAULT_LEASE_SECONDS = 120


class QueueLimitError(RuntimeError):
    """Raised when the research queue is at capacity."""


class JobCancelledError(RuntimeError):
    """Raised when cooperative cancellation is triggered at a checkpoint."""


def _canonical_hash(job_type: str, instrument: str, timeframe: str, params: dict, seed: int | None) -> str:
    blob = json.dumps(
        {"job_type": job_type, "instrument": instrument, "timeframe": timeframe, "params": params, "seed": seed},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def validate_job_request(
    *,
    job_type: str,
    instrument: str,
    timeframe: str,
    params: dict[str, Any] | None = None,
    seed: int | None = None,
) -> tuple[str, str, str, dict[str, Any]]:
    jt = job_type.strip().lower()
    if jt not in VALID_JOB_TYPES:
        raise ValueError(f"Unsupported job_type '{job_type}'. Allowed: {sorted(VALID_JOB_TYPES)}")
    inst = instrument.strip().upper()
    if inst not in VALID_INSTRUMENTS:
        raise ValueError(f"Unsupported instrument '{instrument}'. Allowed: {sorted(VALID_INSTRUMENTS)}")
    tf = timeframe.strip()
    if tf not in VALID_TIMEFRAMES:
        raise ValueError(f"Unsupported timeframe '{timeframe}'. Allowed: {sorted(VALID_TIMEFRAMES)}")
    clean_params = dict(params or {})
    if len(json.dumps(clean_params)) > 8192:
        raise ValueError("Job parameters payload exceeds 8KB limit")
    sims = clean_params.get("simulations")
    if sims is not None:
        if not isinstance(sims, int) or sims < 10 or sims > 5000:
            raise ValueError("simulations must be an integer between 10 and 5000")
    if seed is not None and (seed < 0 or seed > 2_147_483_647):
        raise ValueError("seed must be between 0 and 2147483647")
    return jt, inst, tf, clean_params


def _job_to_dict(row: ResearchJobRow) -> dict[str, Any]:
    return {
        "job_id": row.job_id,
        "job_type": row.job_type,
        "status": row.status,
        "actor": row.actor,
        "instrument": row.instrument,
        "timeframe": row.timeframe,
        "dataset_version": row.dataset_version,
        "cost_schedule_version": row.cost_schedule_version,
        "code_version": row.code_version,
        "seed": row.seed,
        "request_hash": row.request_hash,
        "params": row.params_json,
        "progress_pct": row.progress_pct,
        "stage": row.stage,
        "stage_detail": row.stage_detail,
        "worker_id": row.worker_id,
        "attempt": row.attempt,
        "max_attempts": row.max_attempts,
        "lease_expires_at": row.lease_expires_at.isoformat() if row.lease_expires_at else None,
        "heartbeat_at": row.heartbeat_at.isoformat() if row.heartbeat_at else None,
        "cancel_requested": row.cancel_requested,
        "error_code": row.error_code,
        "error_message": row.error_message,
        "result_summary": row.result_summary,
        "result_ref": row.result_ref,
        "runtime_ms": row.runtime_ms,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "status_url": f"/api/research/jobs/{row.job_id}",
        "result_url": f"/api/research/jobs/{row.job_id}/result",
    }


def _add_event(s, job_id: str, stage: str, status: str, progress_pct: float | None = None, message: str | None = None) -> None:
    s.add(
        ResearchJobEventRow(
            event_id=new_id("rjev"),
            job_id=job_id,
            at=timeutil.now_utc(),
            stage=stage,
            status=status,
            progress_pct=progress_pct,
            message=(message or "")[:500] or None,
        )
    )


def enqueue_job(
    db: Database,
    *,
    job_type: str,
    actor: str = "owner",
    instrument: str = "CRUDEOIL",
    timeframe: str = "15m",
    params: dict[str, Any] | None = None,
    seed: int | None = 42,
    cost_schedule_version: str = "mcx-crude-2026-v1",
    code_version: str = "phase6",
    max_attempts: int = 2,
) -> dict[str, Any]:
    jt, inst, tf, clean_params = validate_job_request(
        job_type=job_type, instrument=instrument, timeframe=timeframe, params=params, seed=seed
    )
    now = timeutil.now_utc()
    job_id = new_id("rjob")
    req_hash = _canonical_hash(jt, inst, tf, clean_params, seed)

    with db.session() as s:
        queued_count = s.execute(
            select(func.count()).select_from(ResearchJobRow).where(ResearchJobRow.status == "QUEUED")
        ).scalar_one()
        if int(queued_count or 0) >= MAX_QUEUED_JOBS:
            raise QueueLimitError(f"Research queue limit ({MAX_QUEUED_JOBS}) reached; wait for queued jobs to finish.")
        row = ResearchJobRow(
            job_id=job_id,
            job_type=jt,
            status="QUEUED",
            actor=actor,
            instrument=inst,
            timeframe=tf,
            cost_schedule_version=cost_schedule_version,
            code_version=code_version,
            seed=seed,
            request_hash=req_hash,
            params_json=clean_params,
            progress_pct=0.0,
            stage="QUEUED",
            stage_detail="Waiting for research worker",
            attempt=0,
            max_attempts=max_attempts,
            cancel_requested=False,
            created_at=now,
            updated_at=now,
        )
        s.add(row)
        s.flush()
        _add_event(s, job_id, "QUEUED", "QUEUED", 0.0, f"Enqueued {jt} for {inst} {tf}")
        return _job_to_dict(row)


def get_job(db: Database, job_id: str) -> dict[str, Any] | None:
    with db.session() as s:
        row = s.get(ResearchJobRow, job_id)
        if not row:
            return None
        events = s.execute(
            select(ResearchJobEventRow)
            .where(ResearchJobEventRow.job_id == job_id)
            .order_by(ResearchJobEventRow.at.asc())
            .limit(100)
        ).scalars().all()
        out = _job_to_dict(row)
        out["events"] = [
            {
                "event_id": e.event_id,
                "at": e.at.isoformat(),
                "stage": e.stage,
                "status": e.status,
                "progress_pct": e.progress_pct,
                "message": e.message,
            }
            for e in events
        ]
        return out


def list_jobs(
    db: Database,
    *,
    status: str | None = None,
    job_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    with db.session() as s:
        q = select(ResearchJobRow)
        cq = select(func.count()).select_from(ResearchJobRow)
        if status:
            q = q.where(ResearchJobRow.status == status.upper())
            cq = cq.where(ResearchJobRow.status == status.upper())
        if job_type:
            q = q.where(ResearchJobRow.job_type == job_type.lower())
            cq = cq.where(ResearchJobRow.job_type == job_type.lower())
        total = int(s.execute(cq).scalar_one() or 0)
        rows = s.execute(
            q.order_by(ResearchJobRow.created_at.desc()).offset(offset).limit(min(limit, 100))
        ).scalars().all()
        return {"total": total, "limit": limit, "offset": offset, "jobs": [_job_to_dict(r) for r in rows]}


def request_cancel(db: Database, job_id: str) -> dict[str, Any] | None:
    now = timeutil.now_utc()
    with db.session() as s:
        row = s.get(ResearchJobRow, job_id)
        if not row:
            return None
        if row.status in TERMINAL_STATUSES:
            return _job_to_dict(row)
        row.cancel_requested = True
        row.updated_at = now
        if row.status == "QUEUED":
            row.status = "CANCELLED"
            row.stage = "CANCELLED"
            row.stage_detail = "Cancelled while queued"
            row.completed_at = now
            _add_event(s, job_id, "CANCELLED", "CANCELLED", row.progress_pct, "Cancelled before worker claim")
        else:
            row.status = "CANCEL_REQUESTED"
            row.stage_detail = "Cancellation requested; waiting for safe checkpoint"
            _add_event(s, job_id, "CANCEL_REQUESTED", "CANCEL_REQUESTED", row.progress_pct, "Cooperative cancel requested")
        return _job_to_dict(row)


def claim_next_job(db: Database, worker_id: str, *, lease_seconds: int = DEFAULT_LEASE_SECONDS) -> dict[str, Any] | None:
    """Atomically claim one queued or expired-lease job if global concurrency=1 allows."""

    now = timeutil.now_utc()
    lease_until = now + timedelta(seconds=lease_seconds)

    with db.session() as s:
        # 1. Fail expired jobs that exhausted max_attempts
        expired_rows = s.execute(
            select(ResearchJobRow).where(
                ResearchJobRow.status.in_(ACTIVE_STATUSES),
                ResearchJobRow.lease_expires_at.is_not(None),
                ResearchJobRow.lease_expires_at <= now,
            )
        ).scalars().all()
        for exp in expired_rows:
            if exp.cancel_requested:
                exp.status = "CANCELLED"
                exp.stage = "CANCELLED"
                exp.completed_at = now
                exp.updated_at = now
                _add_event(s, exp.job_id, "CANCELLED", "CANCELLED", exp.progress_pct, "Expired while cancel requested")
            elif exp.attempt >= exp.max_attempts:
                exp.status = "FAILED"
                exp.error_code = "LEASE_EXPIRED"
                exp.error_message = "Worker lease expired after maximum attempts"
                exp.completed_at = now
                exp.updated_at = now
                _add_event(s, exp.job_id, "FAILED", "FAILED", exp.progress_pct, "Lease expired; max attempts reached")
            else:
                exp.status = "QUEUED"
                exp.worker_id = None
                exp.lease_expires_at = None
                exp.stage = "REQUEUED"
                exp.stage_detail = "Requeued after worker lease expiry"
                exp.updated_at = now
                _add_event(s, exp.job_id, "REQUEUED", "QUEUED", exp.progress_pct, "Requeued after lease expiry")
        s.flush()

        # 2. Enforce global heavy-job concurrency = 1
        active_count = s.execute(
            select(func.count()).select_from(ResearchJobRow).where(ResearchJobRow.status.in_(ACTIVE_STATUSES))
        ).scalar_one()
        if int(active_count or 0) > 0:
            return None

        # 3. Pick oldest QUEUED job (use FOR UPDATE SKIP LOCKED on PostgreSQL)
        q = select(ResearchJobRow).where(ResearchJobRow.status == "QUEUED").order_by(ResearchJobRow.created_at.asc()).limit(1)
        if db.engine.dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)
        candidate = s.execute(q).scalar_one_or_none()
        if not candidate:
            return None

        res = s.execute(
            update(ResearchJobRow)
            .where(ResearchJobRow.job_id == candidate.job_id, ResearchJobRow.status == "QUEUED")
            .values(
                status="CLAIMED",
                worker_id=worker_id,
                attempt=candidate.attempt + 1,
                lease_expires_at=lease_until,
                heartbeat_at=now,
                started_at=candidate.started_at or now,
                updated_at=now,
                stage="CLAIMED",
                stage_detail=f"Claimed by {worker_id}",
            )
        )
        if res.rowcount != 1:
            return None
        s.expire(candidate)
        claimed = s.get(ResearchJobRow, candidate.job_id)
        if not claimed:
            return None
        _add_event(s, claimed.job_id, "CLAIMED", "CLAIMED", claimed.progress_pct, f"Claimed by {worker_id} (attempt {claimed.attempt})")
        return _job_to_dict(claimed)


def heartbeat_job(
    db: Database,
    job_id: str,
    worker_id: str,
    *,
    progress_pct: float | None = None,
    stage: str | None = None,
    stage_detail: str | None = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> bool:
    """Update heartbeat & progress; return True if cancellation was requested."""

    now = timeutil.now_utc()
    with db.session() as s:
        row = s.get(ResearchJobRow, job_id)
        if not row or row.worker_id != worker_id:
            return True
        if row.cancel_requested or row.status == "CANCEL_REQUESTED":
            return True
        row.status = "RUNNING"
        row.heartbeat_at = now
        row.lease_expires_at = now + timedelta(seconds=lease_seconds)
        row.updated_at = now
        if progress_pct is not None:
            row.progress_pct = round(float(progress_pct), 2)
        if stage is not None:
            row.stage = stage
        if stage_detail is not None:
            row.stage_detail = stage_detail[:500]
        if stage is not None:
            _add_event(s, job_id, stage, "RUNNING", row.progress_pct, stage_detail)
        return bool(row.cancel_requested)


def complete_job(
    db: Database,
    job_id: str,
    result_summary: dict[str, Any],
    *,
    result_ref: str | None = None,
    runtime_ms: int | None = None,
    status: str = "SUCCEEDED",
) -> dict[str, Any] | None:
    now = timeutil.now_utc()
    with db.session() as s:
        row = s.get(ResearchJobRow, job_id)
        if not row:
            return None
        row.result_summary = result_summary
        row.result_ref = result_ref
        row.runtime_ms = runtime_ms
        row.progress_pct = 100.0
        row.status = status
        row.stage = status
        row.stage_detail = "Completed"
        row.completed_at = now
        row.updated_at = now
        row.lease_expires_at = None
        _add_event(s, job_id, status, status, 100.0, f"Completed in {runtime_ms or 0}ms")
        return _job_to_dict(row)


def cancel_job_at_checkpoint(db: Database, job_id: str) -> dict[str, Any] | None:
    now = timeutil.now_utc()
    with db.session() as s:
        row = s.get(ResearchJobRow, job_id)
        if not row:
            return None
        row.status = "CANCELLED"
        row.stage = "CANCELLED"
        row.stage_detail = "Cancelled cleanly at checkpoint"
        row.completed_at = now
        row.updated_at = now
        row.lease_expires_at = None
        _add_event(s, job_id, "CANCELLED", "CANCELLED", row.progress_pct, "Cancelled cleanly at checkpoint")
        return _job_to_dict(row)


def fail_job(
    db: Database,
    job_id: str,
    error_code: str,
    error_message: str,
    *,
    retryable: bool = False,
) -> dict[str, Any] | None:
    now = timeutil.now_utc()
    safe_msg = str(error_message)[:1000]
    with db.session() as s:
        row = s.get(ResearchJobRow, job_id)
        if not row:
            return None
        if retryable and row.attempt < row.max_attempts and not row.cancel_requested:
            row.status = "QUEUED"
            row.worker_id = None
            row.lease_expires_at = None
            row.error_code = error_code
            row.error_message = safe_msg
            row.stage = "RETRY_QUEUED"
            row.stage_detail = f"Requeued after {error_code}"
            row.updated_at = now
            _add_event(s, job_id, "RETRY_QUEUED", "QUEUED", row.progress_pct, safe_msg)
        else:
            row.status = "FAILED"
            row.error_code = error_code
            row.error_message = safe_msg
            row.stage = "FAILED"
            row.stage_detail = error_code
            row.completed_at = now
            row.updated_at = now
            row.lease_expires_at = None
            _add_event(s, job_id, "FAILED", "FAILED", row.progress_pct, f"{error_code}: {safe_msg}")
        return _job_to_dict(row)


def record_worker_heartbeat(
    db: Database,
    worker_id: str,
    version: str,
    status: str,
    *,
    current_job_id: str | None = None,
    last_completed_job_id: str | None = None,
    last_error: str | None = None,
) -> None:
    now = timeutil.now_utc()
    with db.session() as s:
        row = s.get(WorkerHeartbeatRow, worker_id)
        if not row:
            row = WorkerHeartbeatRow(
                worker_id=worker_id,
                version=version,
                status=status,
                started_at=now,
                last_heartbeat_at=now,
                current_job_id=current_job_id,
                concurrency=1,
                last_completed_job_id=last_completed_job_id,
                last_error=last_error,
            )
            s.add(row)
        else:
            row.version = version
            row.status = status
            row.last_heartbeat_at = now
            row.current_job_id = current_job_id
            if last_completed_job_id:
                row.last_completed_job_id = last_completed_job_id
            if last_error is not None:
                row.last_error = last_error[:500]


def get_worker_status(db: Database, *, stale_after_seconds: int = 45) -> dict[str, Any]:
    now = timeutil.now_utc()
    with db.session() as s:
        workers = s.execute(
            select(WorkerHeartbeatRow).order_by(WorkerHeartbeatRow.last_heartbeat_at.desc())
        ).scalars().all()
        queued = int(s.execute(select(func.count()).select_from(ResearchJobRow).where(ResearchJobRow.status == "QUEUED")).scalar_one() or 0)
        running = int(s.execute(select(func.count()).select_from(ResearchJobRow).where(ResearchJobRow.status.in_(ACTIVE_STATUSES))).scalar_one() or 0)
        active_workers = []
        any_live = False
        for w in workers:
            age_s = round((now - w.last_heartbeat_at).total_seconds(), 1)
            live = age_s <= stale_after_seconds and w.status != "STOPPED"
            if live:
                any_live = True
            active_workers.append(
                {
                    "worker_id": w.worker_id,
                    "version": w.version,
                    "status": "ONLINE" if live else ("STOPPED" if w.status == "STOPPED" else "STALE"),
                    "heartbeat_age_seconds": age_s,
                    "last_heartbeat_at": w.last_heartbeat_at.isoformat(),
                    "current_job_id": w.current_job_id,
                    "concurrency": w.concurrency,
                    "last_completed_job_id": w.last_completed_job_id,
                    "last_error": w.last_error,
                }
            )
        return {
            "worker_available": any_live,
            "queued_count": queued,
            "running_count": running,
            "max_concurrency": 1,
            "workers": active_workers,
        }


def _load_db_candles(db: Database, instrument: str, timeframe: str, limit: int | None = None) -> list[Candle]:
    from datetime import timezone as _tz

    with db.session() as s:
        q = (
            select(MarketCandle)
            .where(MarketCandle.symbol == instrument.upper(), MarketCandle.timeframe == timeframe, MarketCandle.closed.is_(True))
            .order_by(MarketCandle.open_time.asc())
        )
        rows = s.execute(q).scalars().all()
        if limit:
            rows = rows[-limit:]
        out: list[Candle] = []
        for r in rows:
            ts = r.open_time.replace(tzinfo=_tz.utc) if r.open_time.tzinfo is None else r.open_time
            out.append(
                Candle(
                    time_ms=int(ts.timestamp() * 1000),
                    timestamp=ts,
                    timestamp_ist=timeutil.to_ist(ts),
                    open=r.open,
                    high=r.high,
                    low=r.low,
                    close=r.close,
                    volume=r.volume,
                    open_interest=r.open_interest,
                    closed=r.closed,
                    locally_built=r.locally_built,
                )
            )
        return out


def execute_research_job(db: Database, job: dict[str, Any], worker_id: str) -> dict[str, Any]:
    """Execute one claimed research job with cooperative checkpoints."""

    t0 = time.perf_counter()
    job_id = job["job_id"]
    jt = job["job_type"]
    inst = job["instrument"]
    tf = job["timeframe"]
    params = job.get("params") or {}

    if heartbeat_job(db, job_id, worker_id, progress_pct=10.0, stage="LOADING_DATA", stage_detail=f"Loading {inst} {tf} candles"):
        raise JobCancelledError("Cancelled during data load")

    candles = _load_db_candles(db, inst, tf, limit=params.get("limit"))
    if len(candles) < 30:
        raise ValueError(f"Insufficient stored candles for {inst} {tf}: found {len(candles)}, need >= 30")

    if heartbeat_job(db, job_id, worker_id, progress_pct=35.0, stage="COMPUTING", stage_detail=f"Running {jt} on {len(candles)} bars"):
        raise JobCancelledError("Cancelled before computation")

    mult = 100.0 if inst == "CRUDEOIL" else 10.0
    if jt == "strategy_compare":
        def _on_strat(name: str, idx: int, total_s: int) -> None:
            pct = 35.0 + (idx / max(total_s, 1)) * 50.0
            if heartbeat_job(db, job_id, worker_id, progress_pct=pct, stage="COMPUTING", stage_detail=f"Evaluating strategy {name} ({idx + 1}/{total_s})", lease_seconds=180):
                raise JobCancelledError(f"Cancelled before strategy {name}")

        result = compare_strategies(candles, instrument=inst, timeframe=tf, use_cost_model=True, contract_multiplier=mult, progress_cb=_on_strat)
    elif jt == "walk_forward_backtest":
        bt = run_backtest(
            candles,
            instrument=inst,
            timeframe=tf,
            strategy_name=str(params.get("strategy_name", "trend_following")),
            contract_multiplier=mult,
        )
        result = bt.model_dump(mode="json")
    elif jt == "monte_carlo":
        sims = int(params.get("simulations", 500))
        seed = job.get("seed") if job.get("seed") is not None else 42
        entry = candles[-1].close
        stop_pts = float(params.get("stop_points", 15.0))
        target_pts = float(params.get("target_points", 30.0))
        side = str(params.get("side", "BUY")).upper()
        target_px = entry + target_pts if side == "BUY" else entry - target_pts
        stop_px = entry - stop_pts if side == "BUY" else entry + stop_pts
        from dataclasses import asdict
        sim = run_bootstrap_time_machine(
            candles,
            entry_price=entry,
            target_price=target_px,
            stop_price=stop_px,
            side=side,
            scenarios=sims,
            horizon_bars=int(params.get("horizon_bars", 16)),
            seed=int(seed),
        )
        result = asdict(sim)
    elif jt == "agent_attribution":
        result = run_agent_attribution(db, candles, instrument=inst, timeframe=tf, contract_multiplier=mult)
    elif jt == "ml_evaluate":
        X, y, _ = build_feature_matrix(candles)
        ev = evaluate_walk_forward(X, y)
        result = {"instrument": inst, "timeframe": tf, "total_bars": len(candles), **(ev or {"status": "INSUFFICIENT_DATA"})}
    elif jt == "regime_analysis":
        from services.research.regime import analyze_regimes

        result = analyze_regimes(candles, instrument=inst, timeframe=tf)
    elif jt == "regime_strategy_evaluation":
        from services.research.phase7_validation import run_regime_strategy_validation

        def _on_val(stage_name: str, idx: int, total_s: int) -> None:
            pct = 35.0 + (idx / max(total_s, 1)) * 50.0
            if heartbeat_job(db, job_id, worker_id, progress_pct=pct, stage="COMPUTING", stage_detail=f"Phase 7 validation: {stage_name}", lease_seconds=180):
                raise JobCancelledError(f"Cancelled during {stage_name}")

        result = run_regime_strategy_validation(candles, instrument=inst, timeframe=tf, progress_cb=_on_val)
    elif jt == "agent_independence_analysis":
        from services.research.phase7_validation import run_agent_independence_study

        result = run_agent_independence_study(db, candles, instrument=inst, timeframe=tf)
    elif jt == "ml_dependence_evaluation":
        from services.research.phase7_validation import run_dependence_aware_ml_validation

        result = run_dependence_aware_ml_validation(candles, instrument=inst, timeframe=tf)
    elif jt == "shadow_outcome_reconciliation":
        from services.research.phase7_validation import reconcile_shadow_outcomes

        result = reconcile_shadow_outcomes(db, candles, horizon_bars=int(params.get("horizon_bars", 4)))
    elif jt == "continuous_series_build":
        from services.market_data.contract_calendar import build_continuous_series

        result = build_continuous_series(
            db,
            instrument=inst,
            timeframe=tf,
            roll_days_before_expiry=int(params.get("roll_days_before_expiry", 3)),
            adjustment_method=str(params.get("adjustment_method", "UNADJUSTED_SPLICE")),
        )
    elif jt == "strategy_generalisation_evaluation":
        from services.research.phase8_prospective import run_strategy_generalisation

        result = run_strategy_generalisation(db, candles, instrument=inst, timeframe=tf, hypothesis_id=params.get("hypothesis_id"))
    elif jt == "regime_robustness_evaluation":
        from services.research.phase8_prospective import run_regime_robustness_study

        result = run_regime_robustness_study(candles, instrument=inst, timeframe=tf)
    elif jt == "ml_generalisation_evaluation":
        from services.research.phase8_prospective import run_ml_generalisation_study

        result = run_ml_generalisation_study(candles, instrument=inst, timeframe=tf)
    else:
        raise ValueError(f"Unsupported job_type: {jt}")

    if heartbeat_job(db, job_id, worker_id, progress_pct=90.0, stage="PERSISTING_RESULT", stage_detail="Persisting research result"):
        raise JobCancelledError("Cancelled before result persistence")

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return complete_job(db, job_id, result, runtime_ms=elapsed_ms) or result
