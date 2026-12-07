import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from app.core.entitlements import COUNTRY_TIMEZONES, validate_free_search_input
from app.gateway.llm_router import LLMGateway
from app.main import app
from app.providers.search import COUNTRY_MERCHANT_WHITELIST, get_search_provider


class _DummySchema(BaseModel):
    ok: bool = True


@pytest.mark.asyncio
async def test_health_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["redis"] == "ok"
    assert "gemini" in body["llm_providers_configured"]
    assert "openai" in body["llm_providers_configured"]


@pytest.mark.asyncio
async def test_biodynamic_calendar_multi_country() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for cc in ("CN", "HK", "US", "UK", "FR", "DE", "CH", "JP", "SG"):
            resp = await client.get(f"/api/v1/biodynamic/calendar?country_code={cc}&days=7")
            assert resp.status_code == 200
            data = resp.json()
            assert data["country_code"] == cc
            assert data["timezone"] == COUNTRY_TIMEZONES[cc]
            assert data["current"] is not None
            assert len(data["slots"]) >= 2
            assert data["summary_banner"] != ""


def test_free_search_input_limits() -> None:
    assert validate_free_search_input("Krug 171").valid is True
    assert validate_free_search_input("拉菲 2018").valid is True
    assert validate_free_search_input("A" * 30).valid is True
    assert validate_free_search_input("A" * 31).valid is False
    assert validate_free_search_input("勃" * 20).valid is True
    assert validate_free_search_input("勃" * 21).valid is False
    assert validate_free_search_input("Krug 171\nSalon 2013").valid is False


@pytest.mark.asyncio
async def test_llm_gateway_switching() -> None:
    gw = LLMGateway()
    assert gw.get_provider("gemini").provider_name == "gemini"
    assert gw.get_provider("openai").provider_name == "openai"
    parsed, meta = await gw.get_provider("mock").generate_json(
        system_prompt="test",
        user_prompt="test",
        response_schema=_DummySchema,
    )
    assert parsed.ok is True
    assert meta.provider == "mock"


@pytest.mark.asyncio
async def test_search_provider_and_whitelists() -> None:
    assert set(COUNTRY_MERCHANT_WHITELIST.keys()) == {
        "CN", "HK", "US", "UK", "FR", "DE", "CH", "JP", "SG"
    }
    for cc, domains in COUNTRY_MERCHANT_WHITELIST.items():
        assert len(domains) >= 3, f"{cc} should have >=3 merchant domains"
    mock_search = get_search_provider("mock")
    results = await mock_search.search("Krug 171", country_code="HK")
    assert len(results) == 1
    assert results[0].url.startswith("https://")
