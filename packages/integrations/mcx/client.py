"""Live REST client for ``https://mcx.stillworks.in`` implementing :class:`MarketDataPort`."""

from __future__ import annotations

import asyncio
import random
import time
from datetime import date, datetime
from typing import Any

import httpx

from packages.common import timeutil
from packages.common.errors import (
    DataUnavailable,
    NotFound,
    NotSupported,
    RateLimited,
    UpstreamAuthRequired,
    UpstreamUnavailable,
)
from packages.common.settings import Settings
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
    ensure_status,
)
from packages.integrations.mcx.resilience import CircuitBreaker, TokenBucket, full_jitter_delay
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


class McxClient(MarketDataPort):
    """Async REST client for the StillWorks MCX market-data service."""

    readonly_provider_name = "mcx-live"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._base_url = settings.mcx_api_base_url.rstrip("/")
        self._rate_limiter = TokenBucket(rate_per_minute=settings.mcx_rate_limit_per_min)
        self._breaker = CircuitBreaker(
            failure_threshold=settings.mcx_circuit_breaker_failures,
            cooldown_seconds=settings.mcx_circuit_breaker_cooldown_seconds,
        )
        self._semaphore = asyncio.Semaphore(settings.mcx_max_concurrency)
        self._rng = random.Random(42)
        self._cache: dict[str, tuple[float, Any]] = {}
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=settings.mcx_request_timeout_seconds,
            verify=settings.mcx_verify_tls,
            transport=transport,
        )

    def _headers(self, *, require_auth: bool = True) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if require_auth:
            key = self._settings.mcx_internal_api_key.get_secret_value() if self._settings.mcx_internal_api_key else None
            if not key:
                raise UpstreamAuthRequired("MCX_INTERNAL_API_KEY is not configured")
            headers["x-api-key"] = key
        return headers

    def _cache_get(self, key: str, ttl_seconds: float) -> Any | None:
        item = self._cache.get(key)
        if item and (time.monotonic() - item[0]) < ttl_seconds:
            return item[1]
        return None

    def _cache_set(self, key: str, value: Any) -> Any:
        self._cache[key] = (time.monotonic(), value)
        return value

    async def _request(self, method: str, path: str, *, require_auth: bool = True, params: dict | None = None) -> dict:
        if not self._breaker.allow_request():
            raise UpstreamUnavailable("MCX circuit breaker is open")
        headers = self._headers(require_auth=require_auth)
        last_exc: Exception | None = None
        for attempt in range(self._settings.mcx_max_retries + 1):
            await self._rate_limiter.acquire()
            retry_exc: httpx.HTTPError | None = None
            async with self._semaphore:
                try:
                    resp = await self._client.request(method, path, headers=headers, params=params)
                except httpx.HTTPError as exc:
                    retry_exc = exc

            if retry_exc is not None:
                last_exc = retry_exc
                self._breaker.record_failure()
                if attempt < self._settings.mcx_max_retries:
                    await asyncio.sleep(
                        full_jitter_delay(attempt, base_delay=self._settings.mcx_retry_base_delay_seconds, rng=self._rng)
                    )
                    continue
                raise UpstreamUnavailable(f"MCX request failed: {type(retry_exc).__name__}") from retry_exc

            if resp.status_code == 401:
                raise UpstreamAuthRequired("MCX API rejected credentials (401)")
            if resp.status_code == 404:
                raise NotFound(f"MCX endpoint or resource not found: {path}")
            if resp.status_code == 429:
                self._breaker.record_failure()
                if attempt < self._settings.mcx_max_retries:
                    await asyncio.sleep(1.5 + attempt * 1.0)
                    continue
                raise RateLimited("MCX API rate limit exceeded (429)")
            if resp.status_code == 501:
                raise NotSupported(f"MCX endpoint unsupported (501): {path}")
            if resp.status_code >= 500:
                self._breaker.record_failure()
                if attempt < self._settings.mcx_max_retries:
                    await asyncio.sleep(
                        full_jitter_delay(attempt, base_delay=self._settings.mcx_retry_base_delay_seconds, rng=self._rng)
                    )
                    continue
                raise UpstreamUnavailable(f"MCX upstream error HTTP {resp.status_code}")

            self._breaker.record_success()
            return resp.json()

        raise UpstreamUnavailable(f"MCX request exhausted retries: {last_exc}")

    async def probe_health(self) -> HealthProbe:
        raw = await self._request("GET", "/api/v1/health", require_auth=False)
        ts = timeutil.parse_iso(raw.get("timestamp")) if raw.get("timestamp") else None
        return HealthProbe(
            ok=bool(raw.get("success") and raw.get("status") == "ok"),
            service=raw.get("service"),
            status=raw.get("status"),
            uptime_seconds=raw.get("uptimeSeconds"),
            timestamp=ts,
            raw=raw,
        )

    async def health(self) -> HealthState:
        probe = await self.probe_health()
        try:
            st = await self.status()
            last_tick = st.last_tick_at
            age_s = (timeutil.now_utc() - last_tick).total_seconds() if last_tick else None
            threshold = st.stale_threshold_ms or self._settings.mcx_stale_threshold_ms
            is_stale = age_s is None or (age_s * 1000.0 > threshold)
            status = DataStatus.LIVE if (st.provider_connected and not is_stale) else DataStatus.STALE
            reasons = []
            if not st.provider_connected:
                reasons.append("provider_disconnected")
            if is_stale:
                reasons.append("stale_or_missing_tick")
            return HealthState(
                upstream_reachable=probe.ok,
                authenticated=True,
                provider=st.tickwire_providers[0] if st.tickwire_providers else None,
                provider_connected=st.provider_connected,
                websocket_state=st.websocket_state,
                session_open=st.session.is_open if st.session else None,
                session_phase=st.session.phase if st.session else None,
                data_status=status,
                last_tick_at=last_tick,
                seconds_since_last_tick=age_s,
                stale_threshold_ms=threshold,
                degradation_reasons=reasons,
            )
        except UpstreamAuthRequired:
            return HealthState(
                upstream_reachable=probe.ok,
                authenticated=False,
                data_status=DataStatus.UNAVAILABLE,
                degradation_reasons=["upstream_auth_required"],
            )

    async def status(self) -> ServiceStatus:
        raw = await self._request("GET", "/api/v1/status")
        sess_raw = raw.get("session") or {}
        session = (
            SessionState(
                exchange=sess_raw.get("exchange", "MCX"),
                segment=sess_raw.get("segment", "MCX_COMM"),
                timezone=sess_raw.get("timezone", "Asia/Kolkata"),
                ist_now=timeutil.parse_iso(sess_raw["istNow"]) if sess_raw.get("istNow") else None,
                is_open=bool(sess_raw.get("isOpen", False)),
                phase=str(sess_raw.get("phase", "UNKNOWN")),
                is_weekday=bool(sess_raw.get("isWeekday", True)),
                us_dst_active=sess_raw.get("usDstActive"),
                session_window_ist=sess_raw.get("sessionWindowIst"),
            )
            if sess_raw
            else None
        )
        stats = raw.get("stats") or {}
        ws = stats.get("websocket") or {}
        val = stats.get("validation") or {}
        return ServiceStatus(
            service=raw.get("service"),
            uptime_seconds=raw.get("uptimeSeconds"),
            timestamp=timeutil.parse_iso(raw["timestamp"]) if raw.get("timestamp") else None,
            tickwire_providers=list(raw.get("tickwireProviders") or []),
            session=session,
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
        raw = await self._request("GET", "/api/v1/provider")
        cap = raw.get("capabilities") or {}
        cfg = raw.get("config") or {}
        capabilities = ProviderCapabilities(
            provider=str(cap.get("provider", "unknown")),
            name=str(cap.get("name", "unknown")),
            docs_url=cap.get("docsUrl"),
            exchange=cap.get("exchange", "MCX"),
            segment=cap.get("segment", "MCX_COMM"),
            realtime_websocket=bool(cap.get("realtimeWebSocket", False)),
            rest_quotes=bool(cap.get("restQuotes", False)),
            market_depth_levels=int(cap.get("marketDepthLevels", 0)),
            historical_daily=bool(cap.get("historicalDaily", False)),
            historical_intraday=bool(cap.get("historicalIntraday", False)),
            historical_intraday_intervals=list(cap.get("historicalIntradayIntervals") or []),
            historical_trades_archive=bool(cap.get("historicalTradesArchive", False)),
            supported_candle_timeframes=list(cap.get("historicalIntradayIntervals") or []),
            raw=raw,
        )
        config = ProviderConfigSnapshot(
            provider=str(cfg.get("provider", capabilities.provider)),
            exchange=cfg.get("exchange", "MCX"),
            auth_mode=cfg.get("authMode"),
            has_client_id=bool(cfg.get("hasClientId", False)),
            has_access_token=bool(cfg.get("hasAccessToken", False)),
            has_totp_credentials=bool(cfg.get("hasTotpCredentials", False)),
            has_oauth_app_credentials=bool(cfg.get("hasOauthAppCredentials", False)),
            internal_auth_configured=bool(cfg.get("internalAuthConfigured", False)),
            stale_threshold_ms=int(cfg.get("staleThresholdMs", 15000)),
            request_timeout_ms=int(cfg.get("requestTimeoutMs", 15000)),
            default_subscription_mode=cfg.get("defaultSubscriptionMode"),
        )
        return ProviderSnapshot(capabilities=capabilities, config=config)

    async def provider_connection(self, *, verify: bool = False) -> ProviderConnection:
        raw = await self._request("GET", "/api/v1/provider/connection", params={"verify": str(verify).lower()})
        conn = raw.get("connection") or {}
        ws = conn.get("websocket") or {}
        auth = conn.get("auth") or {}
        return ProviderConnection(
            provider=conn.get("provider"),
            connected=ws.get("connected"),
            websocket_state=ws.get("state"),
            token_expired=auth.get("tokenExpired"),
            last_tick_at=timeutil.parse_iso(ws["lastTickAt"]) if ws.get("lastTickAt") else None,
            raw=raw,
        )

    async def instruments(self) -> list[InstrumentSpec]:
        cached = self._cache_get("instruments", 300.0)
        if cached is not None:
            return cached
        raw = await self._request("GET", "/api/v1/instruments")
        out: list[InstrumentSpec] = []
        for item in raw.get("instruments") or []:
            out.append(
                InstrumentSpec(
                    symbol=item["symbol"],
                    name=item["name"],
                    exchange=item.get("exchange", "MCX"),
                    exchange_segment=item.get("segment", "MCX_COMM"),
                    instrument_type=item.get("instrumentType", "FUTCOM"),
                    currency=item.get("currency", "INR"),
                    price_unit=item.get("priceUnit", "INR / barrel"),
                    contract_size_barrels=int(item["contractSizeBarrels"]),
                    tick_size_inr=float(item["tickSizeInr"]),
                    tick_value_inr=float(item["tickValueInr"]),
                    asset_class=AssetClass(item.get("assetClass", "future")),
                )
            )
        return self._cache_set("instruments", out)

    def _parse_contract(self, item: dict[str, Any], *, symbol_fallback: str = "CRUDEOIL") -> Contract:
        exp_str = str(item.get("expiryDate") or item.get("expiry") or "")
        exp_date = date.fromisoformat(exp_str[:10])
        raw_opt = item.get("optionType")
        opt_type = OptionType(str(raw_opt).upper()) if raw_opt and str(raw_opt).upper() in ("CE", "PE") else None
        raw_strike = item.get("strikePrice") if item.get("strikePrice") is not None else item.get("strikeInr")
        strike_val = float(raw_strike) if raw_strike is not None else None
        inst_type = str(item.get("instrumentType") or ("OPTFUT" if opt_type else "FUTCOM"))
        raw_asset = item.get("assetClass")
        if raw_asset:
            asset_cls = AssetClass(raw_asset)
        elif opt_type is not None or inst_type.upper().startswith("OPT"):
            asset_cls = AssetClass.OPTION
        else:
            asset_cls = AssetClass.FUTURE
        raw_tick = item.get("tickSizeInr") if item.get("tickSizeInr") is not None else item.get("tickSize")
        tick_inr = float(raw_tick) if raw_tick is not None else (0.1 if opt_type else 1.0)
        tick_paise = int(item.get("tickSizePaise") if item.get("tickSizePaise") is not None else round(tick_inr * 100))
        return Contract(
            exchange=item.get("exchange", "MCX"),
            exchange_segment=item.get("segment", "MCX_COMM"),
            security_id=str(item["securityId"]),
            underlying_symbol=item.get("underlyingSymbol", symbol_fallback),
            trading_symbol=item.get("tradingSymbol", f"{symbol_fallback}FUT"),
            canonical_symbol=item.get("canonicalSymbol", f"{symbol_fallback}@{exp_date.isoformat()}"),
            display_name=item.get("displayName") or item.get("name"),
            instrument_type=inst_type,
            asset_class=asset_cls,
            expiry_date=exp_date,
            expiry_month=item.get("expiryMonth", exp_date.strftime("%Y-%m")),
            contract_size_barrels=int(item.get("contractSizeBarrels", 100 if symbol_fallback == "CRUDEOIL" else 10)),
            tick_size_paise=tick_paise,
            tick_size_inr=tick_inr,
            strike_inr=strike_val,
            option_type=opt_type,
            provenance=Provenance.live(provider=self.readonly_provider_name),
        )

    async def instrument(self, symbol: str) -> Contract:
        active = await self.contracts_active()
        ref = active.get(symbol.upper())
        if not ref:
            raise NotFound(f"No active contract for {symbol}")
        specs = {s.symbol: s for s in await self.instruments()}
        spec = specs.get(symbol.upper())
        barrels = spec.contract_size_barrels if spec else (100 if symbol.upper() == "CRUDEOIL" else 10)
        tick = spec.tick_size_inr if spec else 1.0
        exp = ref.expiry_date or date.today()
        return Contract(
            security_id=ref.security_id,
            underlying_symbol=ref.root,
            trading_symbol=ref.trading_symbol or f"{ref.root}FUT",
            canonical_symbol=f"{ref.root}@{exp.isoformat()}",
            expiry_date=exp,
            expiry_month=exp.strftime("%Y-%m"),
            contract_size_barrels=barrels,
            tick_size_paise=int(round(tick * 100)),
            tick_size_inr=tick,
            provenance=ref.provenance,
        )

    async def contracts(self, root: str | None = None, *, refresh: bool = False) -> list[Contract]:
        """Resolve currently active contracts via ``contracts_active()`` + ``instrument()`` (not an all-expiry master)."""

        active = await self.contracts_active()
        out = []
        for sym in active:
            if root and sym.upper() != root.upper():
                continue
            out.append(await self.instrument(sym))
        return out

    async def contracts_active(self) -> dict[str, ActiveContractRef]:
        """Fetch active front-month contract references from ``GET /api/v1/contracts/active``."""

        cached = self._cache_get("contracts_active", 300.0)
        if cached is not None:
            return cached
        raw = await self._request("GET", "/api/v1/contracts/active")
        contracts_map = raw.get("activeContracts") or raw.get("contracts") or {}
        prov = Provenance.live(provider=self.readonly_provider_name)
        out: dict[str, ActiveContractRef] = {}
        for root, item in contracts_map.items():
            exp = date.fromisoformat(str(item["expiryDate"])[:10]) if item.get("expiryDate") else None
            out[root.upper()] = ActiveContractRef(
                root=root.upper(),
                security_id=str(item["securityId"]),
                trading_symbol=item.get("tradingSymbol"),
                expiry_date=exp,
                provenance=prov,
            )
        return self._cache_set("contracts_active", out)

    async def contracts_expiries(self) -> dict[str, list[date]]:
        """Fetch expiry dates per root from ``GET /api/v1/contracts/expiries`` (dates only; no per-expiry security IDs)."""

        raw = await self._request("GET", "/api/v1/contracts/expiries")
        exp_map = raw.get("expiries") or {}
        return {k.upper(): [date.fromisoformat(str(d)[:10]) for d in v] for k, v in exp_map.items()}

    async def quote(self, symbol: str, *, rest: bool = True) -> MarketQuote:
        key = f"quote:{symbol.upper()}"
        cached = self._cache_get(key, 3.0)
        if cached is not None:
            return cached
        raw = await self._request("GET", f"/api/v1/market/quote/{symbol}")
        return self._cache_set(key, self._parse_quote(symbol, raw))

    async def ticker(self, symbol: str) -> MarketQuote:
        raw = await self._request("GET", f"/api/v1/market/ticker/{symbol}")
        return self._parse_quote(symbol, raw)

    def _parse_quote(self, symbol: str, raw: dict[str, Any]) -> MarketQuote:
        inst = raw.get("instrument") or {}
        contract = self._parse_contract(inst, symbol_fallback=symbol.upper())
        d = raw.get("data") or {}
        depth_raw = raw.get("depth")
        depth = None
        if depth_raw:
            depth = Depth(
                levels=int(depth_raw.get("levels", 5)),
                buy=[DepthLevel(price=x["price"], quantity=x["quantity"], orders=x.get("orders")) for x in (depth_raw.get("buy") or [])[:5]],
                sell=[DepthLevel(price=x["price"], quantity=x["quantity"], orders=x.get("orders")) for x in (depth_raw.get("sell") or [])[:5]],
            )
        ex_ts = timeutil.parse_iso(raw["exchangeTimestamp"]) if raw.get("exchangeTimestamp") else timeutil.now_utc()
        rx_ts = timeutil.now_utc()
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
            received_at=rx_ts,
            data_status=ensure_status(raw.get("dataStatus")),
            provenance=Provenance.live(provider=self.readonly_provider_name),
            provider=raw.get("provider"),
        )

    async def depth(self, symbol: str) -> DepthSnapshot:
        raw = await self._request("GET", f"/api/v1/market/depth/{symbol}")
        d = raw.get("depth") or raw.get("data") or {}
        depth = Depth(
            levels=int(d.get("levels", 5)),
            buy=[DepthLevel(price=x["price"], quantity=x["quantity"], orders=x.get("orders")) for x in (d.get("buy") or [])[:5]],
            sell=[DepthLevel(price=x["price"], quantity=x["quantity"], orders=x.get("orders")) for x in (d.get("sell") or [])[:5]],
        )
        ex_ts = timeutil.parse_iso(raw["exchangeTimestamp"]) if raw.get("exchangeTimestamp") else timeutil.now_utc()
        return DepthSnapshot(
            symbol=symbol.upper(),
            contract=None,
            depth=depth,
            data_status=ensure_status(raw.get("dataStatus")),
            exchange_timestamp=ex_ts,
            received_at=timeutil.now_utc(),
            provider=raw.get("provider"),
            provenance=Provenance.live(provider=self.readonly_provider_name),
            raw=raw,
        )

    async def ohlc(self, symbol: str) -> OhlcSnapshot:
        raw = await self._request("GET", f"/api/v1/market/ohlc/{symbol}")
        d = raw.get("data") or raw
        ex_ts = timeutil.parse_iso(raw["exchangeTimestamp"]) if raw.get("exchangeTimestamp") else timeutil.now_utc()
        return OhlcSnapshot(
            symbol=symbol.upper(),
            contract=None,
            open=d.get("open"),
            high=d.get("high"),
            low=d.get("low"),
            close=d.get("close"),
            previous_close=d.get("previousClose"),
            ltp=d.get("ltp"),
            average_price=d.get("averagePrice"),
            volume=d.get("volume"),
            data_status=ensure_status(raw.get("dataStatus")),
            exchange_timestamp=ex_ts,
            received_at=timeutil.now_utc(),
            provider=raw.get("provider"),
            provenance=Provenance.live(provider=self.readonly_provider_name),
            raw=raw,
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
        params: dict[str, Any] = {"timeframe": tf.value, "limit": limit}
        if start:
            params["from"] = start.isoformat() if isinstance(start, datetime) else start
        if end:
            params["to"] = end.isoformat() if isinstance(end, datetime) else end
        if not use_cache:
            params["useCache"] = "false"
        cache_key = f"candles:{symbol.upper()}:{tf.value}:{limit}:{params.get('from','')}:{params.get('to','')}"
        if use_cache:
            cached = self._cache_get(cache_key, 15.0)
            if cached is not None:
                return cached
        raw = await self._request("GET", f"/api/v1/history/candles/{symbol}", params=params)
        candles = []
        for c in raw.get("candles") or []:
            ts = timeutil.parse_iso(c["timestamp"])
            time_ms = int(c.get("timeMs") or c.get("time_ms") or (ts.timestamp() * 1000))
            candles.append(
                Candle(
                    time_ms=time_ms,
                    timestamp=ts,
                    timestamp_ist=timeutil.to_ist(ts),
                    open=float(c["open"]),
                    high=float(c["high"]),
                    low=float(c["low"]),
                    close=float(c["close"]),
                    volume=c.get("volume"),
                    open_interest=c.get("openInterest"),
                    closed=bool(c.get("closed", True)),
                )
            )
        series = CandleSeries(
            symbol=symbol.upper(),
            timeframe=tf,
            data_status=ensure_status(raw.get("dataStatus"), default=DataStatus.HISTORICAL),
            candles=candles,
            provenance=Provenance.live(provider=self.readonly_provider_name),
            provider=raw.get("provider"),
        )
        return self._cache_set(cache_key, series) if use_cache else series

    async def history_trades(self, symbol: str) -> None:
        await self._request("GET", f"/api/v1/history/trades/{symbol}")

    async def history_available(self, symbol: str) -> HistoryAvailability:
        raw = await self._request("GET", f"/api/v1/history/available/{symbol}")
        return HistoryAvailability(
            symbol=symbol.upper(),
            supported_timeframes=tuple(raw.get("supportedCandleTimeframes") or raw.get("supportedTimeframes") or ()),
            intraday_max_lookback_years=raw.get("intradayMaxLookbackYears"),
            max_window_days_per_request=raw.get("maxWindowDaysPerRequest"),
            daily_lookback=raw.get("dailyLookback"),
            historical_trades_supported=raw.get("historicalTradesSupported", False),
            provider=raw.get("provider"),
            provenance=Provenance.live(provider=self.readonly_provider_name),
            raw=raw,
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
        q: dict[str, Any] = {"timeframe": tf.value, "limit": limit, **(params or {})}
        raw = await self._request("GET", f"/api/v1/indicators/{kind.lower()}/{symbol}", params=q)
        points = [
            IndicatorPoint(
                timestamp=timeutil.parse_iso(p["timestamp"]),
                close=p.get("close"),
                value=p.get("value"),
            )
            for p in (raw.get("series") or [])
        ]
        return IndicatorSeries(
            indicator=kind.upper(),
            params=params or {},
            timeframe=tf,
            series=points,
            latest=points[-1] if points else None,
            data_status=ensure_status(raw.get("dataStatus"), default=DataStatus.HISTORICAL),
            provenance=Provenance.live(provider=self.readonly_provider_name),
        )

    async def options_expiries(self, root: str | None = None) -> list[date]:
        raw = await self._request("GET", "/api/v1/options/expiries", params={"root": root} if root else None)
        return [date.fromisoformat(str(d)[:10]) for d in (raw.get("expiries") or [])]

    async def options_contracts(
        self,
        root: str,
        *,
        expiry: date | str | None = None,
        option_type: OptionType | str | None = None,
    ) -> list[Contract]:
        params: dict[str, Any] = {"root": root}
        if expiry:
            params["expiry"] = expiry.isoformat() if isinstance(expiry, date) else expiry
        if option_type:
            params["optionType"] = str(option_type)
        raw = await self._request("GET", "/api/v1/options/contracts", params=params)
        return [self._parse_contract(item, symbol_fallback=root.upper()) for item in (raw.get("contracts") or [])]

    async def options_chain(
        self,
        root: str,
        *,
        expiry: date | str | None = None,
        strikes: int = 12,
    ) -> OptionChain:
        params: dict[str, Any] = {"strikes": strikes}
        if expiry:
            params["expiry"] = expiry.isoformat() if isinstance(expiry, date) else expiry
        cache_key = f"options_chain:{root.upper()}:{strikes}:{params.get('expiry','')}"
        cached = self._cache_get(cache_key, 15.0)
        if cached is not None:
            return cached
        raw = await self._request("GET", f"/api/v1/options/chain/{root}", params=params)
        legs: list[OptionLeg] = []
        if raw.get("chain"):
            for row in raw.get("chain") or []:
                strike = float(row.get("strikePrice") or row.get("strikeInr") or 0.0)
                for opt_key in ("CE", "PE"):
                    leg_raw = row.get(opt_key)
                    if not isinstance(leg_raw, dict):
                        continue
                    legs.append(
                        OptionLeg(
                            security_id=str(leg_raw.get("securityId")) if leg_raw.get("securityId") is not None else None,
                            trading_symbol=leg_raw.get("tradingSymbol"),
                            canonical_symbol=leg_raw.get("canonicalSymbol"),
                            strike_inr=float(leg_raw.get("strikePrice") or leg_raw.get("strikeInr") or strike),
                            option_type=OptionType(leg_raw.get("optionType") or opt_key),
                            ltp=leg_raw.get("ltp"),
                            bid=leg_raw.get("bid"),
                            ask=leg_raw.get("ask"),
                            volume=leg_raw.get("volume"),
                            open_interest=leg_raw.get("openInterest"),
                            iv=leg_raw.get("iv"),
                            delta=leg_raw.get("delta"),
                            gamma=leg_raw.get("gamma"),
                            theta_per_day=leg_raw.get("thetaPerDay") if leg_raw.get("thetaPerDay") is not None else leg_raw.get("theta"),
                            vega=leg_raw.get("vega"),
                        )
                    )
        else:
            legs = [
                OptionLeg(
                    security_id=l.get("securityId"),
                    trading_symbol=l.get("tradingSymbol"),
                    canonical_symbol=l.get("canonicalSymbol"),
                    strike_inr=float(l["strikeInr"]),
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
                for l in (raw.get("legs") or [])
            ]
        underlying = raw.get("underlying") or {}
        chain = OptionChain(
            root=InstrumentRoot(root.upper()),
            expiry=date.fromisoformat(str(raw["expiry"])[:10]),
            underlying_ltp=raw.get("underlyingLtp") if raw.get("underlyingLtp") is not None else underlying.get("ltp"),
            atm_strike=raw.get("atmStrike"),
            pcr=raw.get("pcr"),
            max_pain_strike=raw.get("maxPainStrike"),
            total_call_oi=raw.get("totalCallOi"),
            total_put_oi=raw.get("totalPutOi"),
            greeks_source=raw.get("greeksSource", "black76-derived"),
            risk_free_rate=raw.get("riskFreeRate"),
            legs=legs,
            data_status=ensure_status(raw.get("dataStatus") or underlying.get("dataStatus")),
            provenance=Provenance.live(provider=self.readonly_provider_name),
        )
        return self._cache_set(cache_key, chain)

    async def aclose(self) -> None:
        await self._client.aclose()


LiveAdapter = McxClient
