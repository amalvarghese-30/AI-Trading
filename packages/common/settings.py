"""Validated application settings with safe defaults.

Design rules:

* Safe by default: ``TRADING_MODE=PAPER`` and ``LIVE_TRADING_ENABLED=false``.
* Risk limits have **no** guessed defaults. When capital/risk is unconfigured
  the risk engine must return a zero order size.
* Secrets are read from the environment only and are never logged. A
  ``config_fingerprint()`` of non-secret fields is stored with every risk
  decision so decisions are replayable.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from packages.common.errors import ConfigError
from packages.schemas.enums import TradingMode


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------ app
    app_name: str = "StillWorks AI Trading Intelligence"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_owner: str = "StillWorks"
    app_version: str = "0.1.0"
    api_prefix: str = "/api"

    # ---------------------------------------------------------- trading mode
    trading_mode: TradingMode = TradingMode.PAPER
    live_trading_enabled: bool = False

    # --------------------------------------------------- market data source
    #: ``live``       -- talk to the real MCX market-data service.
    #: ``fixture``    -- replay recorded/anonymised fixtures (no network).
    #: ``synthetic``  -- deterministic demo generator, clearly labelled.
    market_data_mode: Literal["live", "fixture", "synthetic"] = "live"
    mcx_api_base_url: str = "https://mcx.stillworks.in"
    mcx_ws_url: str = "wss://mcx.stillworks.in/ws/v1/market"
    mcx_status_ws_url: str = "wss://mcx.stillworks.in/ws/v1/status"
    mcx_internal_api_key: SecretStr | None = None
    #: Set True only in a local/dev environment where TLS interception exists.
    mcx_verify_tls: bool = True

    # Documented upstream limits, verified at runtime where possible.
    mcx_rate_limit_per_min: int = Field(default=120, ge=1, le=6000)
    mcx_request_timeout_seconds: float = Field(default=15.0, gt=0, le=60)
    mcx_max_retries: int = Field(default=3, ge=0, le=10)
    mcx_retry_base_delay_seconds: float = Field(default=0.4, gt=0, le=10)
    mcx_circuit_breaker_failures: int = Field(default=5, ge=1, le=50)
    mcx_circuit_breaker_cooldown_seconds: float = Field(default=30.0, gt=0, le=600)
    mcx_stale_threshold_ms: int = Field(default=15_000, ge=1_000, le=120_000)
    mcx_max_concurrency: int = Field(default=4, ge=1, le=32)

    default_instrument: Literal["CRUDEOIL", "CRUDEOILM"] = "CRUDEOIL"
    watchlist: list[str] = Field(default_factory=lambda: ["CRUDEOIL", "CRUDEOILM"])
    display_timezone: str = "Asia/Kolkata"

    # ------------------------------------------------------------- storage
    database_url: str = "sqlite+pysqlite:///./var/stillworks.db"
    redis_url: str | None = None
    #: Directory for locally captured market data (opt-in recorder output).
    capture_dir: str = "./var/captures"
    #: Directory holding recorded/anonymised fixture bundles.
    fixture_dir: str = "./tests/fixtures/mcx"

    # -------------------------------------------------------------- capture
    tick_recorder_enabled: bool = False
    tick_recorder_max_disk_mb: int = Field(default=512, ge=10, le=10_240)
    tick_recorder_max_file_mb: int = Field(default=64, ge=1, le=1024)
    tick_recorder_disk_reserve_mb: int = Field(default=2048, ge=256, le=50_000)
    tick_recorder_queue_size: int = Field(default=1000, ge=50, le=50_000)
    tick_recorder_rotate_seconds: int = 900
    options_collector_enabled: bool = False
    options_collector_interval_seconds: int = Field(default=300, ge=60, le=3600)
    shadow_observer_enabled: bool = False
    shadow_observer_interval_seconds: int = Field(default=900, ge=60, le=3600)
    shadow_reconcile_interval_seconds: int = Field(default=900, ge=60, le=86400)
    ws_stream_enabled: bool = False
    contract_sync_interval_seconds: int = Field(default=3600, ge=300, le=86400)
    backfill_scheduler_enabled: bool = False
    backfill_interval_seconds: int = Field(default=1800, ge=300, le=86400)
    autonomous_research_enabled: bool = False
    autonomous_research_interval_seconds: int = Field(default=900, ge=180, le=86400)
    eod_synthesis_enabled: bool = False
    eod_synthesis_hour_ist: int = Field(default=23, ge=0, le=23)
    eod_synthesis_minute_ist: int = Field(default=56, ge=0, le=59)

    # ------------------------------------------------------------- whatsapp
    whatsapp_service_url: str = "http://whatsapp:3001"
    whatsapp_internal_token: SecretStr | None = None
    whatsapp_notifications_enabled: bool = True

    # ------------------------------------------------------------ news/LLM
    news_collection_enabled: bool = True
    news_poll_interval_seconds: int = Field(default=300, ge=30, le=86_400)
    news_max_articles_per_source_per_poll: int = Field(default=25, ge=1, le=500)
    news_user_agent: str = "StillWorksAITrading/0.1 (private research; contact owner)"
    news_http_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    news_allow_only_configured_sources: bool = True

    #: Per-source enable flags. Keys are source slugs, values are booleans.
    news_source_flags: dict[str, bool] = Field(default_factory=dict)

    llm_provider: str | None = None
    llm_model: str | None = None
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=45.0, gt=0, le=300)
    llm_max_output_tokens: int = Field(default=1200, ge=128, le=32_000)
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_max_cost_usd: float = Field(default=0.25, ge=0.0, le=100.0)
    llm_enabled: bool = False

    # --------------------------------------------------------------- risk
    #: No guessed values. ``None`` means "not configured" and the risk engine
    #: will refuse to size any order.
    risk_capital_inr: float | None = None
    risk_max_risk_per_trade_inr: float | None = None
    risk_max_daily_loss_inr: float | None = None
    risk_max_weekly_loss_inr: float | None = None
    risk_max_open_positions: int | None = None
    risk_max_lots_per_order: int | None = None
    risk_max_gross_exposure_inr: float | None = None
    risk_min_reward_risk_ratio: float | None = 3.0
    risk_max_spread_ticks: float | None = None
    risk_pause_window_minutes_around_high_impact_events: int = 0
    #: Rule 01/02/03/04: Trade with only HALF capital (50% active, 50% locked backup),
    #: 2% max daily loss of active half, and Screen Off lockout when daily limit is hit.
    risk_use_half_capital_rule: bool = True
    risk_active_capital_fraction: float = Field(default=0.50, gt=0.0, le=1.0)
    risk_daily_loss_pct_of_active: float = Field(default=0.02, gt=0.0, le=0.20)
    risk_enforce_screen_off_on_daily_limit: bool = True
    #: In PAPER mode with synthetic/fixture market data the pipeline may run
    #: end-to-end, but every artifact is tagged SIMULATED and a live order is
    #: still impossible (hard invariant, covered by tests).
    risk_allow_simulated_data_for_paper: bool = True

    # ----------------------------------------------------------- execution
    paper_auto_execute: bool = False
    paper_starting_cash_inr: float = Field(default=500_000.0, gt=0)
    paper_latency_ms: int = Field(default=250, ge=0, le=10_000)
    paper_partial_fill_enabled: bool = True
    paper_default_fee_bps: float = Field(default=0.0, ge=0, le=100)
    #: MCX crude oil futures exchange transaction charges and statutory levies
    #: are NOT hard-coded. They must be filled from verified contract/broker
    #: metadata; a zero value here means "unconfigured", and the results layer
    #: reports costs as unconfigured rather than reporting false net P&L.
    fees_configured: bool = False
    fee_brokerage_per_order_inr: float | None = None
    fee_brokerage_bps: float | None = None
    fee_exchange_bps: float | None = None
    fee_gst_bps: float | None = None
    fee_stt_bps: float | None = None
    fee_stamp_duty_bps: float | None = None
    fee_sebi_turnover_bps: float | None = None

    execution_order_type_allowlist: list[str] = Field(default_factory=lambda: ["LIMIT", "MARKET"])
    execution_max_orders_per_minute: int = Field(default=6, ge=1, le=120)
    kill_switch_enabled: bool = False

    # --------------------------------------------------------------- auth
    session_secret: SecretStr | None = None
    owner_password: SecretStr | None = None
    researcher_password: SecretStr | None = None
    viewer_password: SecretStr | None = None
    session_ttl_minutes: int = Field(default=720, ge=5, le=10_080)
    cors_allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # ----------------------------------------------------------- analytics
    backtest_default_slippage_ticks: float = Field(default=1.0, ge=0, le=20)
    backtest_default_spread_ticks: float = Field(default=1.0, ge=0, le=20)
    monte_carlo_default_paths: int = Field(default=2_000, ge=100, le=50_000)
    monte_carlo_max_paths: int = Field(default=20_000, ge=100, le=200_000)
    indicator_min_warmup_bars: int = Field(default=250, ge=50, le=5_000)

    # -------------------------------------------------------- observability
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_json: bool = True
    metrics_enabled: bool = True
    audit_retention_days: int = Field(default=2_555, ge=30)

    @field_validator("watchlist")
    @classmethod
    def _validate_watchlist(cls, value: list[str]) -> list[str]:
        allowed = {"CRUDEOIL", "CRUDEOILM"}
        cleaned = [item.strip().upper() for item in value if item and item.strip()]
        if not cleaned:
            raise ValueError("watchlist must not be empty")
        unknown = [item for item in cleaned if item not in allowed]
        if unknown:
            raise ValueError(f"unsupported instrument roots in watchlist: {unknown}")
        return cleaned

    @field_validator("mcx_api_base_url", "mcx_ws_url", "mcx_status_ws_url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        stripped = value.strip().rstrip("/")
        if not stripped.startswith(("https://", "wss://", "http://", "ws://")):
            raise ValueError(f"invalid URL scheme: {value}")
        return stripped

    @model_validator(mode="after")
    def _enforce_safety_invariants(self) -> Settings:
        if self.live_trading_enabled and self.trading_mode not in {
            TradingMode.LIVE_APPROVAL_REQUIRED,
        }:
            raise ValueError(
                "LIVE_TRADING_ENABLED=true requires TRADING_MODE=LIVE_APPROVAL_REQUIRED; "
                "refusing to start with an ambiguous live configuration"
            )
        if self.trading_mode is TradingMode.LIVE_APPROVAL_REQUIRED and not self.live_trading_enabled:
            raise ValueError("TRADING_MODE=LIVE_APPROVAL_REQUIRED requires LIVE_TRADING_ENABLED=true")
        if self.market_data_mode == "live" and self.mcx_internal_api_key is None:
            # Not fatal: the platform starts in disconnected mode and reports it
            # truthfully. Live market endpoints will return UPSTREAM_AUTH_REQUIRED.
            pass
        if self.llm_enabled and not self.llm_provider:
            raise ValueError("LLM_ENABLED=true requires LLM_PROVIDER to be configured")
        if self.app_env == "production":
            if self.session_secret is None:
                raise ConfigError("SESSION_SECRET is required in production")
            if self.trading_mode is TradingMode.PAPER and not self.fees_configured:
                # Allowed, but costs will be reported as unconfigured.
                pass
        return self

    # ------------------------------------------------------------- helpers
    def has_mcx_credentials(self) -> bool:
        key = self.mcx_internal_api_key
        return bool(key is not None and key.get_secret_value().strip())

    def mcx_api_key(self) -> str | None:
        if not self.has_mcx_credentials():
            return None
        return self.mcx_internal_api_key.get_secret_value().strip()  # type: ignore[union-attr]

    def has_llm(self) -> bool:
        return bool(self.llm_enabled and self.llm_provider)

    def has_risk_capital(self) -> bool:
        return bool(self.risk_capital_inr and self.risk_capital_inr > 0)

    def config_fingerprint(self) -> str:
        """Stable hash of the non-secret configuration that affects decisions."""

        payload = {
            "trading_mode": str(self.trading_mode),
            "live_trading_enabled": self.live_trading_enabled,
            "market_data_mode": self.market_data_mode,
            "default_instrument": self.default_instrument,
            "watchlist": sorted(self.watchlist),
            "display_timezone": self.display_timezone,
            "risk_capital_inr": self.risk_capital_inr,
            "risk_max_risk_per_trade_inr": self.risk_max_risk_per_trade_inr,
            "risk_max_daily_loss_inr": self.risk_max_daily_loss_inr,
            "risk_max_weekly_loss_inr": self.risk_max_weekly_loss_inr,
            "risk_max_open_positions": self.risk_max_open_positions,
            "risk_max_lots_per_order": self.risk_max_lots_per_order,
            "risk_max_gross_exposure_inr": self.risk_max_gross_exposure_inr,
            "risk_min_reward_risk_ratio": self.risk_min_reward_risk_ratio,
            "risk_max_spread_ticks": self.risk_max_spread_ticks,
            "fees_configured": self.fees_configured,
            "fee_brokerage_per_order_inr": self.fee_brokerage_per_order_inr,
            "fee_brokerage_bps": self.fee_brokerage_bps,
            "fee_exchange_bps": self.fee_exchange_bps,
            "fee_gst_bps": self.fee_gst_bps,
            "fee_stt_bps": self.fee_stt_bps,
            "fee_stamp_duty_bps": self.fee_stamp_duty_bps,
            "fee_sebi_turnover_bps": self.fee_sebi_turnover_bps,
            "paper_starting_cash_inr": self.paper_starting_cash_inr,
            "execution_order_type_allowlist": sorted(self.execution_order_type_allowlist),
        }
        blob = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        return hashlib.sha256(blob).hexdigest()[:16]

    def public_summary(self) -> dict:
        """Non-secret configuration summary safe to return over the API."""

        return {
            "app_name": self.app_name,
            "app_env": self.app_env,
            "app_version": self.app_version,
            "trading_mode": str(self.trading_mode),
            "live_trading_enabled": self.live_trading_enabled,
            "market_data_mode": self.market_data_mode,
            "mcx_api_base_url": self.mcx_api_base_url,
            "mcx_configured": self.has_mcx_credentials(),
            "default_instrument": self.default_instrument,
            "watchlist": self.watchlist,
            "display_timezone": self.display_timezone,
            "llm_configured": self.has_llm(),
            "llm_provider": self.llm_provider if self.has_llm() else None,
            "llm_model": self.llm_model if self.has_llm() else None,
            "risk_capital_configured": self.has_risk_capital(),
            "fees_configured": self.fees_configured,
            "config_fingerprint": self.config_fingerprint(),
            "news_collection_enabled": self.news_collection_enabled,
            "tick_recorder_enabled": self.tick_recorder_enabled,
            "schema_version": "1.0.0",
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()
