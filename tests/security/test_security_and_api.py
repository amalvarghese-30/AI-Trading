from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from apps.api.main import create_app
from packages.common.settings import Settings
from services.news_intelligence.url_safety import UnsafeUrlError, UrlSafetyPolicy, ensure_safe_url


@pytest.mark.security
def test_ssrf_guard_blocks_private_and_metadata_urls():
    policy = UrlSafetyPolicy(host_allowlist=())
    with pytest.raises(UnsafeUrlError):
        ensure_safe_url("http://169.254.169.254/latest/meta-data/", policy=policy)
    with pytest.raises(UnsafeUrlError):
        ensure_safe_url("https://localhost:8000/admin", policy=policy)
    with pytest.raises(UnsafeUrlError):
        ensure_safe_url("file:///etc/passwd", policy=policy)
    with pytest.raises(UnsafeUrlError):
        ensure_safe_url("https://user:pass@www.eia.gov/rss", policy=policy)

    safe = ensure_safe_url("https://www.eia.gov/rss/todayinenergy.xml", policy=UrlSafetyPolicy(host_allowlist=("eia.gov",)))
    assert safe.host == "www.eia.gov"


@pytest.mark.integration
def test_end_to_end_api_paper_workflow(test_settings: Settings):
    app = create_app(test_settings)
    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["trading_mode"] == "PAPER"
        assert h.json()["live_trading_enabled"] is False

        ov = client.get("/api/market/overview")
        assert ov.status_code == 200
        assert ov.json()["quote"]["symbol"] == "CRUDEOIL"

        cyc = client.post("/api/research/run?symbol=CRUDEOIL")
        assert cyc.status_code == 200
        assert cyc.json()["decision"]["decision"] in ("BUY", "SELL", "NO_TRADE")

        qb = client.post("/api/quant/backtest?symbol=CRUDEOIL")
        assert qb.status_code == 200
        assert "backtest" in qb.json()

        po = client.post(
            "/api/execution/paper-order",
            json={
                "instrument": "CRUDEOIL",
                "asset_class": "option",
                "option_type": "CE",
                "strike_inr": 5850,
                "expiry": "2027-01-15",
                "side": "BUY",
                "position_effect": "OPEN_LONG",
                "lots": 1,
                "order_type": "LIMIT",
                "limit_price": 84.0,
            },
        )
        assert po.status_code == 200
        assert po.json()["status"] == "FILLED"

        ks = client.post("/api/risk/kill-switch?enabled=true")
        assert ks.status_code == 200
        assert ks.json()["kill_switch_enabled"] is True
