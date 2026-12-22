"""Deterministic fixture adapter replaying recorded/anonymised MCX payloads."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from packages.common import timeutil
from packages.common.errors import DataUnavailable, NotSupported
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
    IndicatorPoint,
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


class FixtureAdapter(MarketDataPort):
    """Reads recorded JSON fixtures from ``fixture_dir``. Never touches network."""

    readonly_provider_name = "mcx-fixture"

    def __init__(self, fixture_dir: str | Path) -> None:
        self._dir = Path(fixture_dir)

    def _load(self, name: str) -> dict[str, Any]:
        path = self._dir / name
        if not path.exists():
            raise DataUnavailable(f"Fixture not found: {path}")
        return json.loads(path.read_text(encoding="utf-8"))

    def _prov(self) -> Provenance:
        return Provenance(data_mode=DataMode.RECORDED_FIXTURE, provider=self.readonly_provider_name)

    async def probe_health(self) -> HealthProbe:
        raw = self._load("health.json")
        return HealthProbe(
            ok=bool(raw.get("success")),
            service=raw.get("service"),
            status=raw.get("status"),
            uptime_seconds=raw.get("uptimeSeconds"),
            timestamp=timeutil.parse_iso(raw["timestamp"]) if raw.get("timestamp") else None,
            raw=raw,
        )

    async def health(self) -> HealthState:
        st = await self.status()
        return HealthState(
            upstream_reachable=True,
            authenticated=True,
            provider="angelone",
            provider_connected=st.provider_connected,
            websocket_state=st.websocket_state,
            session_open=st.session.is_open if st.session else True,
            session_phase=st.session.phase if st.session else "OPEN",
            data_status=DataStatus.SIMULATED,
            last_tick_at=st.last_tick_at,
            seconds_since_last_tick=1.0,
            stale_threshold_ms=st.stale_threshold_ms or 15000,
            degradation_reasons=["recorded_fixture_mode"],
        )

    async def status(self) -> ServiceStatus:
        raw = self._load("status.json")
        s = raw.get("session") or {}
        stats = raw.get("stats") or {}
        ws = stats.get("websocket") or {}
        val = stats.get("validation") or {}
        return ServiceStatus(
            service=raw.get("service"),
            uptime_seconds=raw.get("uptimeSeconds"),
            timestamp=timeutil.parse_iso(raw["timestamp"]) if raw.get("timestamp") else None,
            tickwire_providers=list(raw.get("tickwireProviders") or []),
            session=SessionState(
                exchange=s.get("exchange", "MCX"),
                segment=s.get("segment", "MCX_COMM"),
                is_open=bool(s.get("isOpen", True)),
                phase=s.get("phase", "OPEN"),
                is_weekday=bool(s.get("isWeekday", True)),
                us_dst_active=s.get("usDstActive"),
                session_window_ist=s.get("sessionWindowIst"),
            ),
            provider_connected=raw.get("providerConnected"),
            stale_threshold_ms=stats.get("staleThresholdMs"),
            websocket_state=ws.get("state"),
            last_tick_at=timeutil.parse_iso(ws["lastTickAt"]) if ws.get("lastTickAt") else None,
            accepted_ticks=val.get("acceptedTicks"),
            duplicate_ticks_dropped=val.get("duplicateTicksDropped"),
            invalid_ticks_rejected=val.get("invalidTicksRejected"),
            tracked_contracts=list(stats.get("trackedContracts") or []),
            raw=raw,
        )

    async def provider_snapshot(self) -> ProviderSnapshot:
        raw = self._load("provider.json")
        cap = raw["capabilities"]
        cfg = raw["config"]
        return ProviderSnapshot(
            capabilities=ProviderCapabilities(
                provider=cap["provider"],
                name=cap["name"],
                docs_url=cap.get("docsUrl"),
                realtime_websocket=bool(cap.get("realtimeWebSocket", True)),
                rest_quotes=bool(cap.get("restQuotes", True)),
                market_depth_levels=int(cap.get("marketDepthLevels", 5)),
                historical_daily=bool(cap.get("historicalDaily", True)),
                historical_intraday=bool(cap.get("historicalIntraday", True)),
                historical_intraday_intervals=list(cap.get("historicalIntradayIntervals") or []),
                historical_trades_archive=bool(cap.get("historicalTradesArchive", False)),
                supported_candle_timeframes=list(cap.get("historicalIntradayIntervals") or []),
                raw=raw,
            ),
            config=ProviderConfigSnapshot(
                provider=cfg["provider"],
                auth_mode=cfg.get("authMode"),
                internal_auth_configured=bool(cfg.get("internalAuthConfigured", True)),
                stale_threshold_ms=int(cfg.get("staleThresholdMs", 15000)),
            ),
        )

    async def provider_connection(self, *, verify: bool = False) -> ProviderConnection:
        return ProviderConnection(provider="angelone", connected=True, websocket_state="CONNECTED", token_expired=False)

    async def instruments(self) -> list[InstrumentSpec]:
        raw = self._load("instruments.json")
        return [
            InstrumentSpec(
                symbol=i["symbol"],
                name=i["name"],
                contract_size_barrels=int(i["contractSizeBarrels"]),
                tick_size_inr=float(i["tickSizeInr"]),
                tick_value_inr=float(i["tickValueInr"]),
                asset_class=AssetClass(i.get("assetClass", "future")),
            )
            for i in raw["instruments"]
        ]

    async def contracts_active(self) -> dict[str, ActiveContractRef]:
        raw = self._load("contracts_active.json")
        return {
            k: ActiveContractRef(
                root=k,
                security_id=v["securityId"],
                trading_symbol=v.get("tradingSymbol"),
                expiry_date=date.fromisoformat(v["expiryDate"]),
                provenance=self._prov(),
            )
            for k, v in raw["contracts"].items()
        }

    async def instrument(self, symbol: str) -> Contract:
        raw = self._load("contracts_active.json")
        item = raw["contracts"].get(symbol.upper())
        if not item:
            raise DataUnavailable(f"No active contract fixture for {symbol}")
        exp = date.fromisoformat(item["expiryDate"])
        return Contract(
            security_id=item["securityId"],
            underlying_symbol=symbol.upper(),
            trading_symbol=item["tradingSymbol"],
            canonical_symbol=item["canonicalSymbol"],
            expiry_date=exp,
            expiry_month=item["expiryMonth"],
            contract_size_barrels=int(item["contractSizeBarrels"]),
            tick_size_paise=int(item["tickSizePaise"]),
            tick_size_inr=float(item["tickSizeInr"]),
            provenance=self._prov(),
        )

    async def contracts(self, root: str | None = None, *, refresh: bool = False) -> list[Contract]:
        active = await self.contracts_active()
        return [await self.instrument(k) for k in active if not root or k == root.upper()]

    async def contracts_expiries(self) -> dict[str, list[date]]:
        active = await self.contracts_active()
        return {k: [v.expiry_date] for k, v in active.items() if v.expiry_date}

    async def quote(self, symbol: str, *, rest: bool = True) -> MarketQuote:
        sym_u = symbol.upper()
        if sym_u.endswith(("CE", "PE")):
            root = "CRUDEOILM" if sym_u.startswith("CRUDEOILM") else "CRUDEOIL"
            ot = OptionType.CE if sym_u.endswith("CE") else OptionType.PE
            opt_list = await self.options_contracts(root, option_type=ot)
            opt_c = opt_list[0]
            now = timeutil.now_utc()
            return MarketQuote(
                symbol=sym_u,
                contract=opt_c,
                data=QuoteData(ltp=84.0, bid=83.0, ask=85.0, volume=1000, open_interest=5000),
                exchange_timestamp=now,
                timestamp_ist=timeutil.to_ist(now),
                received_at=now,
                data_status=DataStatus.LIVE,
                provenance=self._prov(),
                provider="fixture",
            )
        raw = self._load(f"quote_{sym_u}.json")
        contract = await self.instrument(symbol)
        d = raw["data"]
        depth_raw = raw.get("depth")
        depth = (
            Depth(
                levels=5,
                buy=[DepthLevel(price=x["price"], quantity=x["quantity"], orders=x.get("orders")) for x in depth_raw["buy"]],
                sell=[DepthLevel(price=x["price"], quantity=x["quantity"], orders=x.get("orders")) for x in depth_raw["sell"]],
            )
            if depth_raw
            else None
        )
        ex_ts = timeutil.parse_iso(raw["exchangeTimestamp"])
        return MarketQuote(
            symbol=symbol.upper(),
            contract=contract,
            data=QuoteData(
                ltp=d.get("ltp"),
                ltq=d.get("ltq"),
                bid=d.get("bid"),
                ask=d.get("ask"),
                bid_size=d.get("bidSize"),
                ask_size=d.get("askSize"),
                open=d.get("open"),
                high=d.get("high"),
                low=d.get("low"),
                close=d.get("close"),
                previous_close=d.get("previousClose"),
                average_price=d.get("averagePrice"),
                volume=d.get("volume"),
                open_interest=d.get("openInterest"),
                previous_open_interest=d.get("previousOpenInterest"),
            ),
            depth=depth,
            exchange_timestamp=ex_ts,
            timestamp_ist=timeutil.to_ist(ex_ts),
            received_at=timeutil.now_utc(),
            data_status=DataStatus.SIMULATED,
            provenance=self._prov(),
            provider=raw.get("provider"),
        )

    async def ticker(self, symbol: str) -> MarketQuote:
        return await self.quote(symbol)

    async def depth(self, symbol: str) -> DepthSnapshot:
        q = await self.quote(symbol)
        return DepthSnapshot(
            symbol=q.symbol,
            contract=q.contract,
            depth=q.depth or Depth(levels=5),
            data_status=q.data_status,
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
            data_status=q.data_status,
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
        raw = self._load(f"candles_{symbol.upper()}_15m.json")
        candles = [
            Candle(
                time_ms=c["timeMs"],
                timestamp=timeutil.parse_iso(c["timestamp"]),
                timestamp_ist=timeutil.to_ist(timeutil.parse_iso(c["timestamp"])),
                open=c["open"],
                high=c["high"],
                low=c["low"],
                close=c["close"],
                volume=c.get("volume"),
                open_interest=c.get("openInterest"),
                closed=c.get("closed", True),
            )
            for c in raw["candles"][-limit:]
        ]
        return CandleSeries(
            symbol=symbol.upper(),
            timeframe=tf,
            data_status=DataStatus.HISTORICAL,
            candles=candles,
            provenance=self._prov(),
            provider=raw.get("provider"),
        )

    async def history_trades(self, symbol: str) -> None:
        raise NotSupported("Historical trades archive is unsupported (501)")

    async def history_available(self, symbol: str) -> HistoryAvailability:
        raw = self._load("history_available_CRUDEOIL.json")
        return HistoryAvailability(
            symbol=symbol.upper(),
            supported_timeframes=tuple(raw["supportedTimeframes"]),
            intraday_max_lookback_years=raw.get("intradayMaxLookbackYears"),
            max_window_days_per_request=raw.get("maxWindowDaysPerRequest"),
            daily_lookback=raw.get("dailyLookback"),
            historical_trades_supported=False,
            provider=raw.get("provider"),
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
        return IndicatorSeries(
            indicator=kind.upper(),
            params=params or {},
            timeframe=tf,
            series=[],
            data_status=DataStatus.HISTORICAL,
            provenance=self._prov(),
        )

    async def options_expiries(self, root: str | None = None) -> list[date]:
        raw = self._load("options_chain_CRUDEOIL.json")
        return [date.fromisoformat(raw["expiry"])]

    async def options_contracts(
        self,
        root: str,
        *,
        expiry: date | str | None = None,
        option_type: OptionType | str | None = None,
    ) -> list[Contract]:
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

    async def options_chain(
        self,
        root: str,
        *,
        expiry: date | str | None = None,
        strikes: int = 12,
    ) -> OptionChain:
        raw = self._load("options_chain_CRUDEOIL.json")
        legs = [
            OptionLeg(
                strike_inr=l["strikeInr"],
                option_type=OptionType(l["optionType"]),
                ltp=l.get("ltp"),
                bid=l.get("bid"),
                ask=l.get("ask"),
                volume=l.get("volume"),
                open_interest=l.get("openInterest"),
                iv=l.get("iv"),
                delta=l.get("delta"),
                gamma=l.get("gamma"),
                theta_per_day=l.get("thetaPerDay"),
                vega=l.get("vega"),
            )
            for l in raw["legs"]
        ]
        return OptionChain(
            root=InstrumentRoot(root.upper()),
            expiry=date.fromisoformat(raw["expiry"]),
            underlying_ltp=raw.get("underlyingLtp"),
            atm_strike=raw.get("atmStrike"),
            pcr=raw.get("pcr"),
            max_pain_strike=raw.get("maxPainStrike"),
            total_call_oi=raw.get("totalCallOi"),
            total_put_oi=raw.get("totalPutOi"),
            greeks_source="black76-derived",
            risk_free_rate=raw.get("riskFreeRate"),
            legs=legs,
            data_status=DataStatus.SIMULATED,
            provenance=self._prov(),
        )

    async def aclose(self) -> None:
        return None
