from __future__ import annotations

from datetime import date
import httpx
import pytest
from pydantic import SecretStr

from packages.common.errors import ConfigError, ContractResolutionError, NotSupported, UpstreamAuthRequired
from packages.common.settings import Settings
from packages.integrations.mcx.client import McxClient
from packages.integrations.mcx.fixture import FixtureAdapter
from packages.schemas.enums import DataStatus
from services.market_data.contract_resolver import ContractResolver
from services.market_data.provider_registry import ProviderCapabilityRegistry


@pytest.mark.contract
async def test_fixture_adapter_and_contract_resolver(test_settings: Settings):
    adapter = FixtureAdapter(test_settings.fixture_dir)
    q = await adapter.quote("CRUDEOIL")
    assert q.symbol == "CRUDEOIL"
    assert q.data_status == DataStatus.SIMULATED
    assert q.contract.contract_size_barrels == 100

    resolver = ContractResolver(adapter)
    contract = await resolver.resolve_active("CRUDEOIL", as_of_date=date(2026, 12, 10))
    assert contract.security_id == "576264"

    with pytest.raises(ContractResolutionError):
        await resolver.resolve_active("CRUDEOIL", as_of_date=date(2026, 12, 25), refresh=True)

    with pytest.raises(NotSupported):
        await adapter.history_trades("CRUDEOIL")


@pytest.mark.contract
async def test_mcx_client_mock_transport_and_secret_redaction(test_settings: Settings):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/health":
            return httpx.Response(200, json={"success": True, "status": "ok"})
        if request.url.path == "/api/v1/history/trades/CRUDEOIL":
            return httpx.Response(501, json={"error": "not supported"})
        if request.url.path == "/api/v1/provider":
            return httpx.Response(200, json={"capabilities": {"provider": "angelone", "name": "Angel", "marketDepthLevels": 6, "historicalTradesArchive": True}, "config": {"provider": "angelone"}})
        if request.url.path == "/api/v1/provider/connection":
            return httpx.Response(200, json={"connection": {"provider": "angelone", "websocket": {"connected": True, "state": "CONNECTED"}}})
        if request.url.path == "/api/v1/history/available/CRUDEOIL":
            return httpx.Response(200, json={"supportedTimeframes": ["15m"], "historicalTradesSupported": False})
        return httpx.Response(404)

    settings_no_key = test_settings.model_copy(update={"mcx_internal_api_key": None})
    client_no_key = McxClient(settings_no_key, transport=httpx.MockTransport(handler))
    probe = await client_no_key.probe_health()
    assert probe.ok is True
    with pytest.raises(UpstreamAuthRequired):
        await client_no_key.history_trades("CRUDEOIL")
    await client_no_key.aclose()

    settings_with_key = test_settings.model_copy(update={"mcx_internal_api_key": SecretStr("super-secret-key-123")})
    client = McxClient(settings_with_key, transport=httpx.MockTransport(handler))
    with pytest.raises(NotSupported):
        await client.history_trades("CRUDEOIL")

    reg = ProviderCapabilityRegistry(client)
    with pytest.raises(ConfigError):
        await reg.refresh("CRUDEOIL", fail_on_conflict=True)
    await client.aclose()
