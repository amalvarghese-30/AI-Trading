"""Deterministic synthetic MCX demo adapter.

Every payload is explicitly tagged ``DataStatus.SIMULATED`` and
``DataMode.SYNTHETIC_DEMO`` so it can never be mistaken for live exchange data.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from packages.common import timeutil
from packages.common.errors import NotSupported
from packages.integrations.mcx.ports import (
    ActiveContractRef,
    DepthSnapshot,
    HealthProbe,
    HistoryAvailability,
    MarketDataPort,
    OhlcSnapshot,
    ProviderConnection,
    ProviderSnapshot,
    coerce_timeframe,
)
from packages.schemas.common import Provenance
from packages.schemas.enums import AssetClass, DataMode, DataStatus, InstrumentRoot, OptionType, Timeframe
from packages.schemas.market import (
    Candle,
    CandleSeries,
    Contract,
    Depth,
    DepthLevel,
    HealthState,
    IndicatorSeries,
    InstrumentSpec,
    MarketQuote,
    OptionChain,
    OptionLeg,
    ProviderCapabilities,
    ProviderConfigSnapshot,
    QuoteData,
    ServiceStatus,
    SessionState,
)


class SyntheticMarketDataAdapter(MarketDataPort):
    readonly_provider_name = "mcx-synthetic-demo"

    def _prov(self) -> Provenance:
        return Provenance(data_mode=DataMode.SYNTHETIC_DEMO, provider=self.readonly_provider_name)

    async def probe_health(self) -> HealthProbe:
        return HealthProbe(ok=True, service="synthetic-demo", status="ok", uptime_seconds=100, timestamp=timeutil.now_utc())

    async def health(self) -> HealthState:
        return HealthState(
            upstream_reachable=True,
            authenticated=True,
            provider="synthetic-demo",
            provider_connected=True,
            websocket_state="SIMULATED",
            session_open=True,
            session_phase="SIMULATED",
            data_status=DataStatus.SIMULATED,
            last_tick_at=timeutil.now_utc(),
            seconds_since_last_tick=0.0,
            degradation_reasons=["synthetic_demo_mode"],
        )

    async def status(self) -> ServiceStatus:
        return ServiceStatus(
            service="synthetic-demo",
            uptime_seconds=100,
            timestamp=timeutil.now_utc(),
            tickwire_providers=["synthetic-demo"],
            session=SessionState(is_open=True, phase="SIMULATED", is_weekday=True),
            provider_connected=True,
            stale_threshold_ms=15000,
            websocket_state="SIMULATED",
            last_tick_at=timeutil.now_utc(),
        )

    async def provider_snapshot(self) -> ProviderSnapshot:
        return ProviderSnapshot(
            capabilities=ProviderCapabilities(
                provider="synthetic-demo",
                name="Synthetic Demo Generator",
                realtime_websocket=False,
                rest_quotes=True,
                market_depth_levels=5,
                historical_daily=True,
                historical_intraday=True,
                historical_intraday_intervals=[tf.value for tf in Timeframe],
                supported_candle_timeframes=[tf.value for tf in Timeframe],
            ),
            config=ProviderConfigSnapshot(provider="synthetic-demo", internal_auth_configured=True),
        )

    async def provider_connection(self, *, verify: bool = False) -> ProviderConnection:
        return ProviderConnection(provider="synthetic-demo", connected=True, websocket_state="SIMULATED")

    async def instruments(self) -> list[InstrumentSpec]:
        return [
            InstrumentSpec(symbol="CRUDEOIL", name="MCX Crude Oil Futures (Demo)", contract_size_barrels=100, tick_size_inr=1.0, tick_value_inr=100.0),
            InstrumentSpec(symbol="CRUDEOILM", name="MCX Crude Oil Mini Futures (Demo)", contract_size_barrels=10, tick_size_inr=1.0, tick_value_inr=10.0),
        ]

    async def instrument(self, symbol: str) -> Contract:
        sym = symbol.upper()
        barrels = 100 if sym == "CRUDEOIL" else 10
        exp = date(2027, 1, 19)
        return Contract(
            security_id="580377" if sym == "CRUDEOIL" else "580378",
            underlying_symbol=sym,
            trading_symbol=f"{sym}19JAN27FUT",
            canonical_symbol=f"{sym}@{exp.isoformat()}",
            expiry_date=exp,
            expiry_month="2027-01",
            contract_size_barrels=barrels,
            tick_size_paise=100,
            tick_size_inr=1.0,
            provenance=self._prov(),
        )

    async def contracts(self, root: str | None = None, *, refresh: bool = False) -> list[Contract]:
        roots = [root.upper()] if root else ["CRUDEOIL", "CRUDEOILM"]
        return [await self.instrument(r) for r in roots]

    async def contracts_active(self) -> dict[str, ActiveContractRef]:
        return {
            "CRUDEOIL": ActiveContractRef(root="CRUDEOIL", security_id="580377", trading_symbol="CRUDEOIL19JAN27FUT", expiry_date=date(2027, 1, 19), provenance=self._prov()),
            "CRUDEOILM": ActiveContractRef(root="CRUDEOILM", security_id="580378", trading_symbol="CRUDEOILM19JAN27FUT", expiry_date=date(2027, 1, 19), provenance=self._prov()),
        }

    async def contracts_expiries(self) -> dict[str, list[date]]:
        return {"CRUDEOIL": [date(2027, 1, 19)], "CRUDEOILM": [date(2027, 1, 19)]}

    async def quote(self, symbol: str, *, rest: bool = True) -> MarketQuote:
        contract = await self.instrument(symbol)
        now = timeutil.now_utc()
        ltp = 5840.0 + round(10.0 * math.sin(now.timestamp() / 60.0), 0)
        return MarketQuote(
            symbol=symbol.upper(),
            contract=contract,
            data=QuoteData(
                ltp=ltp,
                ltq=2,
                bid=ltp - 1.0,
                ask=ltp + 1.0,
                bid_size=15,
                ask_size=12,
                open=5810.0,
                high=max(5855.0, ltp),
                low=min(5795.0, ltp),
                close=ltp,
                previous_close=5805.0,
                average_price=5828.0,
                volume=16500,
                open_interest=12300,
                previous_open_interest=12000,
            ),
            depth=Depth(
                levels=5,
                buy=[DepthLevel(price=ltp - 1 - i, quantity=10 + i * 3, orders=3 + i) for i in range(5)],
                sell=[DepthLevel(price=ltp + 1 + i, quantity=9 + i * 3, orders=2 + i) for i in range(5)],
            ),
            exchange_timestamp=now,
            timestamp_ist=timeutil.to_ist(now),
            received_at=now,
            data_status=DataStatus.SIMULATED,
            provenance=self._prov(),
            provider="synthetic-demo",
        )

    async def ticker(self, symbol: str) -> MarketQuote:
        return await self.quote(symbol)

    async def depth(self, symbol: str) -> DepthSnapshot:
        q = await self.quote(symbol)
        return DepthSnapshot(
            symbol=q.symbol,
            contract=q.contract,
            depth=q.depth or Depth(levels=5),
            data_status=DataStatus.SIMULATED,
            exchange_timestamp=q.exchange_timestamp,
            received_at=q.received_at,
            provenance=self._prov(),
        )

    async def ohlc(self, symbol: str) -> OhlcSnapshot:
        q = await self.quote(symbol)
        return OhlcSnapshot(
            symbol=q.symbol,
            contract=q.contract,
            open=q.data.open,
            high=q.data.high,
            low=q.data.low,
            close=q.data.close,
            previous_close=q.data.previous_close,
            ltp=q.data.ltp,
            average_price=q.data.average_price,
            volume=q.data.volume,
            data_status=DataStatus.SIMULATED,
            exchange_timestamp=q.exchange_timestamp,
            received_at=q.received_at,
            provenance=self._prov(),
        )

    async def history_candles(
        self,
        symbol: str,
        timeframe: Timeframe | str,
        *,
        start: datetime | str | None = None,
        end: datetime | str | None = None,
        limit: int = 200,
        use_cache: bool = True,
    ) -> CandleSeries:
        tf = coerce_timeframe(timeframe)
        step_minutes = {"1m": 1, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "1h": 60, "1d": 1440}[tf.value]
        now = timeutil.now_utc().replace(second=0, microsecond=0)
        candles: list[Candle] = []
        price = 5780.0
        for i in range(min(limit, 120)):
            ts = now - timedelta(minutes=step_minutes * (min(limit, 120) - i))
            delta = round(4.0 * math.sin(i / 4.0) + 0.5, 1)
            o = round(price, 1)
            c = round(price + delta, 1)
            h = round(max(o, c) + 4.0, 1)
            l = round(min(o, c) - 4.0, 1)
            price = c
            candles.append(
                Candle(
                    time_ms=int(ts.timestamp() * 1000),
                    timestamp=ts,
                    timestamp_ist=timeutil.to_ist(ts),
                    open=o,
                    high=h,
                    low=l,
                    close=c,
                    volume=1000.0 + (i % 10) * 120.0,
                    open_interest=12000.0 + i * 5.0,
                    closed=True,
                )
            )
        return CandleSeries(
            symbol=symbol.upper(),
            timeframe=tf,
            data_status=DataStatus.SIMULATED,
            candles=candles,
            provenance=self._prov(),
            provider="synthetic-demo",
        )

    async def history_trades(self, symbol: str) -> None:
        raise NotSupported("Historical trades archive is unsupported (501)")

    async def history_available(self, symbol: str) -> HistoryAvailability:
        return HistoryAvailability(
            symbol=symbol.upper(),
            supported_timeframes=tuple(tf.value for tf in Timeframe),
            historical_trades_supported=False,
            provider="synthetic-demo",
            provenance=self._prov(),
        )

    async def indicator(
        self,
        kind: str,
        symbol: str,
        timeframe: Timeframe | str,
        *,
        params: dict[str, int | float] | None = None,
        limit: int = 200,
    ) -> IndicatorSeries:
        tf = coerce_timeframe(timeframe)
        return IndicatorSeries(indicator=kind.upper(), params=params or {}, timeframe=tf, data_status=DataStatus.SIMULATED, provenance=self._prov())

    async def options_expiries(self, root: str | None = None) -> list[date]:
        return [date(2027, 1, 15)]

    async def options_contracts(self, root: str, *, expiry: date | str | None = None, option_type: OptionType | str | None = None) -> list[Contract]:
        sym = root.upper()
        exp = date.fromisoformat(str(expiry)[:10]) if expiry else date(2027, 1, 15)
        barrels = 100 if sym == "CRUDEOIL" else 10
        out: list[Contract] = []
        for idx, ot in enumerate((OptionType.CE, OptionType.PE)):
            if option_type and ot.value != str(option_type).upper():
                continue
            out.append(
                Contract(
                    security_id=f"{'588' if sym == 'CRUDEOIL' else '589'}{680 + idx}",
                    underlying_symbol=sym,
                    trading_symbol=f"{sym}15JAN275850{ot.value}",
                    canonical_symbol=f"{sym}@{exp.isoformat()}:5850{ot.value}",
                    instrument_type="OPTFUT",
                    option_type=ot,
                    strike_inr=5850.0,
                    expiry_date=exp,
                    expiry_month=exp.strftime("%Y-%m"),
                    contract_size_barrels=barrels,
                    tick_size_paise=10,
                    tick_size_inr=0.1,
                    provenance=self._prov(),
                )
            )
        return out

    async def options_chain(self, root: str, *, expiry: date | str | None = None, strikes: int = 12) -> OptionChain:
        return OptionChain(
            root=InstrumentRoot(root.upper()),
            expiry=date(2027, 1, 15),
            underlying_ltp=5840.0,
            atm_strike=5850.0,
            legs=[
                OptionLeg(security_id="588680", trading_symbol=f"{root.upper()}15JAN275850CE", canonical_symbol=f"{root.upper()}@2027-01-15:5850CE", strike_inr=5850.0, option_type=OptionType.CE, ltp=84.0, bid=82.0, ask=86.0, iv=0.33, delta=0.50),
                OptionLeg(security_id="588681", trading_symbol=f"{root.upper()}15JAN275850PE", canonical_symbol=f"{root.upper()}@2027-01-15:5850PE", strike_inr=5850.0, option_type=OptionType.PE, ltp=91.0, bid=89.0, ask=93.0, iv=0.33, delta=-0.50),
            ],
            data_status=DataStatus.SIMULATED,
            provenance=self._prov(),
        )

    async def aclose(self) -> None:
        return None
