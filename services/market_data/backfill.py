"""Resumable, contract-aware historical MCX candle backfill & readiness service."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import desc, func, select

from packages.common import timeutil
from packages.common.ids import new_id
from packages.db.base import Database
from packages.db.models import DataCollectionJobRow, MarketCandle
from packages.integrations.mcx.ports import MarketDataPort
from packages.schemas.enums import DataMode
from packages.schemas.market import Candle
from services.market_data.contract_resolver import ContractResolver

log = logging.getLogger(__name__)

_WINDOW_DAYS: dict[str, int] = {
    "1m": 3,
    "3m": 5,
    "5m": 7,
    "10m": 10,
    "15m": 10,
    "30m": 15,
    "1h": 45,
    "1d": 365,
}
_TF_SECONDS: dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "1d": 86400,
}


class HistoricalBackfillService:
    """Paginated, idempotent, resumable historical candle collector."""

    def __init__(self, db: Database, market_port: MarketDataPort, resolver: ContractResolver) -> None:
        self._db = db
        self._market = market_port
        self._resolver = resolver
        self._cancelled_jobs: set[str] = set()

    def cancel_job(self, job_id: str) -> dict:
        self._cancelled_jobs.add(job_id)
        with self._db.session() as s:
            jr = s.get(DataCollectionJobRow, job_id)
            if jr and jr.status in ("QUEUED", "RUNNING"):
                jr.status = "CANCELLED"
                jr.completed_at = timeutil.now_utc()
            return self._job_to_dict(jr) if jr else {"job_id": job_id, "status": "NOT_FOUND"}

    async def run_backfill(
        self,
        *,
        instrument: str = "CRUDEOIL",
        timeframe: str = "15m",
        days_back: int = 60,
        requested_start: datetime | None = None,
        requested_end: datetime | None = None,
        job_id: str | None = None,
        rate_limit_delay: float = 0.35,
    ) -> dict:
        now = timeutil.now_utc()
        end_dt = requested_end or now
        start_dt = requested_start or (end_dt - timedelta(days=days_back))
        contract = await self._resolver.resolve_active(instrument, as_of_date=timeutil.to_ist(end_dt).date())

        jid = job_id or new_id("job")
        cursor = end_dt
        tot_recv = tot_ins = tot_dup = tot_inv = tot_miss = 0
        actual_min: datetime | None = None
        actual_max: datetime | None = None

        if job_id:
            with self._db.session() as s:
                existing = s.get(DataCollectionJobRow, job_id)
                if existing:
                    if existing.cursor_end:
                        cursor = existing.cursor_end
                    start_dt = existing.requested_start
                    end_dt = existing.requested_end
                    tot_recv = existing.records_received
                    tot_ins = existing.records_inserted
                    tot_dup = existing.duplicates_detected
                    tot_inv = existing.invalid_records
                    tot_miss = existing.missing_intervals
                    actual_min = existing.actual_start
                    actual_max = existing.actual_end

        with self._db.session() as s:
            row = s.get(DataCollectionJobRow, jid)
            if row is None:
                row = DataCollectionJobRow(
                    job_id=jid,
                    instrument=instrument.upper(),
                    contract_id=contract.security_id,
                    timeframe=timeframe,
                    requested_start=start_dt,
                    requested_end=end_dt,
                    cursor_end=cursor,
                    source_provider=self._market.readonly_provider_name if hasattr(self._market, "readonly_provider_name") else "mcx-live",
                    status="RUNNING",
                    started_at=now,
                )
                s.add(row)
            else:
                row.status = "RUNNING"
                row.error = None

        win_days = _WINDOW_DAYS.get(timeframe, 14)
        tf_sec = _TF_SECONDS.get(timeframe, 900)
        empty_streak = 0
        limitation_reason: str | None = None

        try:
            while cursor > start_dt:
                if jid in self._cancelled_jobs:
                    return self.cancel_job(jid)
                win_start = max(start_dt, cursor - timedelta(days=win_days))
                series = await self._market.history_candles(
                    instrument,
                    timeframe,
                    start=win_start,
                    end=cursor,
                    limit=5000,
                    use_cache=False,
                )
                recv = len(series.candles)
                tot_recv += recv
                valid: list[Candle] = []
                future_cutoff = timeutil.now_utc() + timedelta(seconds=60)
                for c in series.candles:
                    if (
                        not c.closed
                        or c.open <= 0
                        or c.close <= 0
                        or c.low <= 0
                        or c.high < max(c.open, c.close, c.low)
                        or c.low > min(c.open, c.close, c.high)
                        or (c.volume is not None and c.volume < 0)
                        or c.timestamp > future_cutoff
                    ):
                        tot_inv += 1
                        continue
                    valid.append(c)

                valid.sort(key=lambda x: x.time_ms)
                if not valid:
                    empty_streak += 1
                else:
                    empty_streak = 0
                    actual_min = min(actual_min, valid[0].timestamp) if actual_min else valid[0].timestamp
                    actual_max = max(actual_max, valid[-1].timestamp) if actual_max else valid[-1].timestamp
                    for k in range(1, len(valid)):
                        gap = (valid[k].timestamp - valid[k - 1].timestamp).total_seconds()
                        if tf_sec * 1.5 < gap < 36_000:
                            tot_miss += max(1, int(round(gap / tf_sec)) - 1)

                ins, dup = self._upsert_batch(
                    valid,
                    symbol=instrument.upper(),
                    canonical_symbol=contract.canonical_symbol,
                    security_id=contract.security_id,
                    timeframe=timeframe,
                    data_mode=DataMode.LIVE_UPSTREAM.value,
                    provider=series.provider or "mcx-live",
                )
                tot_ins += ins
                tot_dup += dup
                cursor = win_start

                with self._db.session() as s:
                    jr = s.get(DataCollectionJobRow, jid)
                    if jr:
                        jr.cursor_end = cursor
                        jr.records_received = tot_recv
                        jr.records_inserted = tot_ins
                        jr.duplicates_detected = tot_dup
                        jr.invalid_records = tot_inv
                        jr.missing_intervals = tot_miss
                        if actual_min:
                            jr.actual_start = actual_min
                        if actual_max:
                            jr.actual_end = actual_max

                if empty_streak >= 3:
                    limitation_reason = f"provider_retention_boundary:3_consecutive_empty_windows_before_{cursor.isoformat()}"
                    break

                if cursor > start_dt and rate_limit_delay > 0:
                    await asyncio.sleep(rate_limit_delay)

            req_span = (end_dt - start_dt).total_seconds()
            is_partial = bool(limitation_reason) or (
                actual_min is not None and (actual_min - start_dt).total_seconds() > max(48 * 3600, req_span * 0.25)
            )
            if is_partial and not limitation_reason:
                limitation_reason = f"partial_coverage:actual_start={actual_min.isoformat() if actual_min else None}_vs_requested={start_dt.isoformat()}"

            with self._db.session() as s:
                jr = s.get(DataCollectionJobRow, jid)
                if jr:
                    jr.status = "PARTIAL" if is_partial else "COMPLETED"
                    jr.error = limitation_reason
                    jr.completed_at = timeutil.now_utc()
                    return self._job_to_dict(jr)
        except Exception as exc:
            log.warning("Backfill job %s failed: %s", jid, exc)
            with self._db.session() as s:
                jr = s.get(DataCollectionJobRow, jid)
                if jr:
                    jr.status = "FAILED"
                    jr.error = f"{type(exc).__name__}: {exc}"
                    return self._job_to_dict(jr)
        return {"job_id": jid, "status": "FAILED"}

    def _upsert_batch(
        self,
        candles: list[Candle],
        *,
        symbol: str,
        canonical_symbol: str,
        security_id: str,
        timeframe: str,
        data_mode: str,
        provider: str,
    ) -> tuple[int, int]:
        if not candles:
            return 0, 0
        times = [c.timestamp for c in candles]
        with self._db.session() as s:
            existing_rows = s.execute(
                select(MarketCandle.open_time).where(
                    MarketCandle.security_id == security_id,
                    MarketCandle.timeframe == timeframe,
                    MarketCandle.data_mode == data_mode,
                    MarketCandle.open_time.in_(times),
                )
            ).scalars().all()
            existing_set = {t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t for t in existing_rows}
            inserted = 0
            dups = 0
            seen_batch: set[datetime] = set()
            for c in candles:
                ts = c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp
                if ts in existing_set or ts in seen_batch:
                    dups += 1
                    continue
                seen_batch.add(ts)
                s.add(
                    MarketCandle(
                        id=new_id("cdl"),
                        symbol=symbol,
                        canonical_symbol=canonical_symbol,
                        security_id=security_id,
                        timeframe=timeframe,
                        open_time=ts,
                        open=c.open,
                        high=c.high,
                        low=c.low,
                        close=c.close,
                        volume=c.volume,
                        open_interest=c.open_interest,
                        closed=c.closed,
                        locally_built=False,
                        data_status="HISTORICAL",
                        data_mode=data_mode,
                        provider=provider,
                    )
                )
                inserted += 1
        return inserted, dups

    @staticmethod
    def _rows_to_candles(rows: list[MarketCandle]) -> list[Candle]:
        out: list[Candle] = []
        for r in rows:
            ts = r.open_time.replace(tzinfo=timezone.utc) if r.open_time.tzinfo is None else r.open_time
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
                    security_id=r.security_id,
                    canonical_symbol=r.canonical_symbol,
                )
            )
        return out

    def load_candles(
        self,
        *,
        instrument: str = "CRUDEOIL",
        timeframe: str = "15m",
        limit: int = 5000,
        security_id: str | None = None,
        canonical_symbol: str | None = None,
    ) -> list[Candle]:
        stmt = select(MarketCandle).where(
            MarketCandle.symbol == instrument.upper(),
            MarketCandle.timeframe == timeframe,
            MarketCandle.closed.is_(True),
        )
        if security_id:
            stmt = stmt.where(MarketCandle.security_id == security_id)
        if canonical_symbol:
            stmt = stmt.where(MarketCandle.canonical_symbol == canonical_symbol)
        with self._db.session() as s:
            rows = s.execute(stmt.order_by(MarketCandle.open_time.asc()).limit(limit)).scalars().all()
        return self._rows_to_candles(rows)

    def load_latest_candles(
        self,
        *,
        instrument: str = "CRUDEOIL",
        timeframe: str = "15m",
        limit: int = 120,
        security_id: str | None = None,
        canonical_symbol: str | None = None,
    ) -> list[Candle]:
        """Return the newest `limit` closed candles in chronological ascending order."""

        stmt = select(MarketCandle).where(
            MarketCandle.symbol == instrument.upper(),
            MarketCandle.timeframe == timeframe,
            MarketCandle.closed.is_(True),
        )
        if security_id:
            stmt = stmt.where(MarketCandle.security_id == security_id)
        if canonical_symbol:
            stmt = stmt.where(MarketCandle.canonical_symbol == canonical_symbol)
        with self._db.session() as s:
            rows = s.execute(stmt.order_by(MarketCandle.open_time.desc()).limit(limit)).scalars().all()
        return self._rows_to_candles(list(reversed(rows)))

    def list_jobs(self, limit: int = 25) -> list[dict]:
        with self._db.session() as s:
            rows = s.execute(select(DataCollectionJobRow).order_by(desc(DataCollectionJobRow.started_at)).limit(limit)).scalars().all()
            return [self._job_to_dict(r) for r in rows]

    def get_coverage(self) -> list[dict]:
        with self._db.session() as s:
            rows = s.execute(
                select(
                    MarketCandle.symbol,
                    MarketCandle.timeframe,
                    func.count(MarketCandle.id),
                    func.min(MarketCandle.open_time),
                    func.max(MarketCandle.open_time),
                ).group_by(MarketCandle.symbol, MarketCandle.timeframe)
            ).all()
        out = []
        for r in rows:
            cnt = int(r[2])
            s_dt, e_dt = r[3], r[4]
            span_days = round((e_dt - s_dt).total_seconds() / 86400.0, 1) if (s_dt and e_dt) else 0.0
            if cnt >= 2000 and span_days >= 30.0:
                tier = "WALK_FORWARD_RESEARCH"
            elif cnt >= 500:
                tier = "INITIAL_EXPLORATION"
            else:
                tier = "DATA_ACCUMULATING"
            out.append(
                {
                    "instrument": r[0],
                    "timeframe": r[1],
                    "candle_count": cnt,
                    "actual_start": s_dt.isoformat() if s_dt else None,
                    "actual_end": e_dt.isoformat() if e_dt else None,
                    "calendar_span_days": span_days,
                    "readiness_tier": tier,
                    "target_2000_met": bool(r[1] == "15m" and cnt >= 2000),
                }
            )
        return out

    @staticmethod
    def _job_to_dict(r: DataCollectionJobRow) -> dict:
        return {
            "job_id": r.job_id,
            "instrument": r.instrument,
            "contract_id": r.contract_id,
            "timeframe": r.timeframe,
            "requested_start": r.requested_start.isoformat() if r.requested_start else None,
            "requested_end": r.requested_end.isoformat() if r.requested_end else None,
            "actual_start": r.actual_start.isoformat() if r.actual_start else None,
            "actual_end": r.actual_end.isoformat() if r.actual_end else None,
            "requested_calendar_span_days": round((r.requested_end - r.requested_start).total_seconds() / 86400.0, 1) if (r.requested_start and r.requested_end) else 0.0,
            "actual_calendar_span_days": round((r.actual_end - r.actual_start).total_seconds() / 86400.0, 1) if (r.actual_start and r.actual_end) else 0.0,
            "records_received": r.records_received,
            "records_inserted": r.records_inserted,
            "duplicates_detected": r.duplicates_detected,
            "invalid_records": r.invalid_records,
            "missing_intervals": r.missing_intervals,
            "source_provider": r.source_provider,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            "status": r.status,
            "gap_taxonomy": (
                "COMPLETE_FOR_REQUESTED_RANGE"
                if r.status == "COMPLETED"
                else (
                    "PARTIAL_PROVIDER_RETENTION"
                    if "retention" in (r.error or "").lower()
                    else ("PARTIAL_VALIDATION_REJECTED" if (r.invalid_records or 0) > 0 and r.records_inserted == 0 else "PARTIAL_UNKNOWN")
                )
            ),
            "error": r.error,
        }
