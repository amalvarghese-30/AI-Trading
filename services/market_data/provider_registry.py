"""Runtime provider capability registry.

Queries ``/provider``, ``/provider/connection``, and ``/history/available/:symbol``
and verifies consistency against manually reviewed provider expectations.
Fails closed on conflicts.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from packages.common.errors import ConfigError
from packages.integrations.mcx.ports import HistoryAvailability, MarketDataPort, ProviderConnection, ProviderSnapshot


REVIEWED_PROVIDER_BASELINES: dict[str, dict] = {
    "angelone": {"max_depth_levels": 5, "historical_trades_archive": False},
    "dhanhq": {"max_depth_levels": 5, "historical_trades_archive": False},
    "synthetic-demo": {"max_depth_levels": 5, "historical_trades_archive": False},
}


@dataclass(frozen=True)
class CapabilityReport:
    snapshot: ProviderSnapshot
    connection: ProviderConnection | None
    history: HistoryAvailability | None
    conflicts: list[str] = field(default_factory=list)


class ProviderCapabilityRegistry:
    def __init__(self, port: MarketDataPort) -> None:
        self._port = port
        self._last_report: CapabilityReport | None = None

    async def refresh(self, symbol: str = "CRUDEOIL", *, fail_on_conflict: bool = True) -> CapabilityReport:
        snapshot = await self._port.provider_snapshot()
        connection = await self._port.provider_connection(verify=False)
        history = await self._port.history_available(symbol)

        conflicts: list[str] = []
        cap = snapshot.capabilities
        if cap.market_depth_levels > 5:
            conflicts.append(f"market_depth_levels={cap.market_depth_levels} exceeds MCX cap of 5")
        if cap.historical_trades_archive:
            conflicts.append("historical_trades_archive reported True despite MCX API 501 spec")

        baseline = REVIEWED_PROVIDER_BASELINES.get(cap.provider.lower())
        if baseline:
            if cap.market_depth_levels and cap.market_depth_levels != baseline["max_depth_levels"]:
                conflicts.append(
                    f"provider {cap.provider} depth={cap.market_depth_levels} != baseline {baseline['max_depth_levels']}"
                )
        if history.historical_trades_supported:
            conflicts.append("history/available reported historicalTradesSupported=True")

        report = CapabilityReport(snapshot=snapshot, connection=connection, history=history, conflicts=conflicts)
        self._last_report = report
        if conflicts and fail_on_conflict:
            raise ConfigError("Provider capability conflict detected", details={"conflicts": conflicts})
        return report

    @property
    def last_report(self) -> CapabilityReport | None:
        return self._last_report
