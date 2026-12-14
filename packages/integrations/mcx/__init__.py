"""MCX market-data integration adapters and port contracts."""

from packages.integrations.mcx.client import LiveAdapter, McxClient
from packages.integrations.mcx.fixture import FixtureAdapter
from packages.integrations.mcx.ports import MarketDataPort
from packages.integrations.mcx.synthetic import SyntheticMarketDataAdapter
from packages.integrations.mcx.ws_client import McxWebSocketClient
from packages.common.settings import Settings


def build_market_data_adapter(settings: Settings) -> MarketDataPort:
    if settings.market_data_mode == "live":
        return McxClient(settings)
    if settings.market_data_mode == "fixture":
        return FixtureAdapter(settings.fixture_dir)
    return SyntheticMarketDataAdapter()


__all__ = [
    "FixtureAdapter",
    "LiveAdapter",
    "MarketDataPort",
    "McxClient",
    "McxWebSocketClient",
    "SyntheticMarketDataAdapter",
    "build_market_data_adapter",
]
