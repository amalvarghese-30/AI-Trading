"""Resumable historical MCX candle backfill & coverage service."""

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
from packages.schemas.enums import DataMode, Timeframe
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
        if job_id:
            with self._db.session() as s:
                existing = s.get(DataCollectionJobRow, job_id)
                if existing and existing.cursor_end:
                    cursor = existing.cursor_end
                    start_dt = existing.requested_start
                    end_dt = existing.requested_end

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
        tot_recv = tot_ins = tot_dup = tot_inv = tot_miss = 0
        actual_min: datetime | None = None
        actual_max: datetime | None = None

        try:
            while cursor > start_dt:
                win_start = max(start_dt, cursor - timedelta(days=win_days))
                series = await self._market.history_candles(
                    instrument,
                    timeframe,
                    start=win_start,
                    end=cursor,
                    limit=500,
                    use_cache=False,
                )
                recv = len(series.candles)
                tot_recv += recv
                valid: list[Candle] = []
                for c in series.candles:
                    if not c.closed or c.open <= 0 or c.close <= 0 or c.high < c.low or c.low <= 0:
                        tot_inv += 1
                        continue
                    valid.append(c)

                valid.sort(key=lambda x: x.time_ms)
                if valid:
                    actual_min = min(actual_min, valid[0].timestamp) if actual_min else valid[0].timestamp
                    actual_max = max(actual_max, valid[-1].timestamp) if actual_max else valid[-1].timestamp
                    for k in range(1, len(valid)):
                        gap = (valid[k].timestamp - valid[k - 1].timestamp).total_seconds()
                        # Count intraday gaps (> 1.5 * tf and < 10h overnight/weekend break)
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

                if cursor > start_dt and rate_limit_delay > 0:
                    await asyncio.sleep(rate_limit_delay)

            with self._db.session() as s:
                jr = s.get(DataCollectionJobRow, jid)
                if jr:
                    jr.status = "COMPLETED"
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

    def load_candles(self, *, instrument: str = "CRUDEOIL", timeframe: str = "15m", limit: int = 5000) -> list[Candle]:
        with self._db.session() as s:
            rows = s.execute(
                select(MarketCandle)
                .where(MarketCandle.symbol == instrument.upper(), MarketCandle.timeframe == timeframe, MarketCandle.closed.is_(True))
                .order_by(MarketCandle.open_time.asc())
                .limit(limit)
            ).scalars().all()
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
                )
            )
        return out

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
        return [
            {
                "instrument": r[0],
                "timeframe": r[1],
                "candle_count": int(r[2]),
                "actual_start": r[3].isoformat() if r[3] else None,
                "actual_end": r[4].isoformat() if r[4] else None,
                "target_2000_met": bool(r[1] == "15m" and int(r[2]) >= 2000),
            }
            for r in rows
        ]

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
            "records_received": r.records_received,
            "records_inserted": r.records_inserted,
            "duplicates_detected": r.duplicates_detected,
            "invalid_records": r.invalid_records,
            "missing_intervals": r.missing_intervals,
            "source_provider": r.source_provider,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            "status": r.status,
            "error": r.error,
        }
