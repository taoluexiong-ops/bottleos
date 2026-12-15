import io

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.providers.search import SearchResultItem
from app.schemas.wine import PriceQuoteOut
from app.services.pricing.engine import _extract_price_from_result, _filter_outliers


@pytest.mark.asyncio
async def test_ingest_parse_text_and_guardrails() -> None:
    menu_text = (
        "Krug 171 ¥3200\n"
        "DRC RSV 2019 Magnum 1500ml ¥88000\n"
        "Carruades de Lafite 2018 ¥4200\n"
        "拉菲 2018 750ml ¥12800"
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/ingest/parse",
            data={"text": menu_text, "country_code": "CN"},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "beta"},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 4
    assert body["requires_selection"] is False
    items = body["items"]

    # Krug 171
    assert items[0]["official_name_fr"] == "Krug Grande Cuvee 171eme Edition"
    assert items[0]["tier"] == 1
    assert items[0]["bottle_size_ml"] == 750

    # DRC RSV Magnum
    assert items[1]["bottle_size_ml"] == 1500
    assert items[1]["vintage"] == "2019"
    assert items[1]["tier"] == 1

    # Bordeaux Second Wine vs Grand Vin
    assert items[2]["is_second_wine"] is True
    assert items[3]["is_second_wine"] is False
    assert items[3]["tier"] == 1


@pytest.mark.asyncio
async def test_ingest_large_menu_and_csv_upload() -> None:
    rows = ["Wine,Vintage,Price"] + [
        f"Domaine Leflaive Puligny-Montrachet 1er Cru Les Pucelles,{2005 + i},{2800 + i * 100}"
        for i in range(17)
    ]
    csv_bytes = "\n".join(rows).encode("utf-8")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/ingest/parse",
            data={"country_code": "HK"},
            files={"file": ("wine_list.csv", io.BytesIO(csv_bytes), "text/csv")},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "beta"},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["input_type"] == "excel"
    assert body["total_count"] >= 16
    assert body["requires_selection"] is True


@pytest.mark.asyncio
async def test_free_tier_entitlement_blocks() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Multi-line blocked for free user
        r1 = await client.post(
            "/api/v1/ingest/parse",
            data={"text": "Krug 171\nSalon 2013", "country_code": "CN"},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "free"},
        )
        assert r1.status_code == 403

        # File upload blocked for free user
        r2 = await client.post(
            "/api/v1/ingest/parse",
            data={"country_code": "CN"},
            files={"file": ("list.csv", io.BytesIO(b"Krug 171,3200"), "text/csv")},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "free"},
        )
        assert r2.status_code == 403

        # Short single-wine search allowed for free user (including cross-currency: FR location + CNY display)
        r3 = await client.get(
            "/api/v1/wines/search",
            params={"q": "Krug 171", "country_code": "FR", "display_currency": "CNY"},
            headers={"X-LLM-Provider": "mock", "X-Search-Provider": "mock", "X-Dev-Tier": "free"},
        )
        assert r3.status_code == 200
        data = r3.json()
        assert data["country_code"] == "FR"
        assert data["pricing"]["display_currency"] == "CNY"
        assert data["pricing"]["price_status"] == "ok"
        assert len(data["pricing"]["quotes"]) >= 1
        assert data["sommelier"]["concise_insights"] != ""


@pytest.mark.asyncio
async def test_analyze_stream_sse_and_anomaly_double_check() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # First parse 2 wines: one with super low menu price (<0.8x mock avg ~2537 CNY) to trigger auto double-check
        parse_resp = await client.post(
            "/api/v1/ingest/parse",
            data={"text": "Krug 171 ¥1200\nSalon 2012 ¥15000", "country_code": "CN"},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "beta"},
        )
        assert parse_resp.status_code == 200
        parsed = parse_resp.json()

        stream_resp = await client.post(
            "/api/v1/wines/analyze-stream",
            json={
                "scan_session_id": parsed["scan_session_id"],
                "country_code": "CN",
                "items": parsed["items"],
            },
            headers={"X-Search-Provider": "mock", "X-Dev-Tier": "beta"},
        )
        assert stream_resp.status_code == 200
        raw_sse = stream_resp.text
        assert "event: session_started" in raw_sse
        assert "event: item_priced" in raw_sse
        assert "event: item_sommelier" in raw_sse
        assert "event: item_double_checked" in raw_sse
        assert "event: completed" in raw_sse

        # Also test manual double-check endpoint
        vintage_id = parsed["items"][0]["wine_vintage_id"]
        dc_resp = await client.post(
            f"/api/v1/wines/{vintage_id}/double-check",
            params={"country_code": "HK", "menu_price": 3200, "menu_currency": "HKD"},
            headers={"X-Search-Provider": "mock", "X-Dev-Tier": "beta"},
        )
        assert dc_resp.status_code == 200
        dc_body = dc_resp.json()
        assert dc_body["display_currency"] == "HKD"
        assert dc_body["cache_hit"] is False
        assert len(dc_body["quotes"]) >= 1


def test_anti_hallucination_lot_split_and_outlier_filter() -> None:
    # 6x750ml case price -> split to single bottle
    lot_item = SearchResultItem(
        title="Chateau Lafite Rothschild 2016 (6x750ml)",
        url="https://www.sothebys.com/lot/123",
        snippet="Sold for $6,000 for 6x750ml original wooden case",
        source_domain="www.sothebys.com",
    )
    res = _extract_price_from_result(lot_item, "USD")
    assert res is not None
    price, cur, note, _pmin, _pmax = res
    assert price == 1000.0
    assert cur == "USD"
    assert note is not None and "6" in note

    # En Primeur / empty bottle rejected
    ep_item = SearchResultItem(
        title="Chateau Lafite Rothschild 2024 En Primeur",
        url="https://www.bbr.com/ep",
        snippet="£450 En Primeur bond",
        source_domain="www.bbr.com",
    )
    assert _extract_price_from_result(ep_item, "GBP") is None

    # Outlier >3x median dropped
    quotes = [
        PriceQuoteOut(
            source_type="ws_ref",
            source_name="ws",
            source_url="https://a",
            price_amount=300,
            currency="USD",
            converted_price=300,
            display_currency="USD",
            checked_at="2026-12-07T00:00:00Z",
        ),
        PriceQuoteOut(
            source_type="local_retail",
            source_name="bbr",
            source_url="https://b",
            price_amount=320,
            currency="USD",
            converted_price=320,
            display_currency="USD",
            checked_at="2026-12-07T00:00:00Z",
        ),
        PriceQuoteOut(
            source_type="auction",
            source_name="bad",
            source_url="https://c",
            price_amount=1500,
            currency="USD",
            converted_price=1500,
            display_currency="USD",
            checked_at="2026-12-07T00:00:00Z",
        ),
    ]
    filtered = _filter_outliers(quotes)
    assert len(filtered) == 2
    assert all(q.converted_price < 400 for q in filtered)
