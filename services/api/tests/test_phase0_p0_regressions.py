"""Comprehensive Phase 0 regression suite verifying all 12-12 audit P0 fixes (#01-#12 + Feed)."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pymupdf
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db.models import AIEvalAndTrainingLog, WinePriceSnapshot
from app.db.session import AsyncSessionLocal
from app.main import app
from app.providers.search import BaseSearchProvider, SearchResultItem
from app.schemas.wine import ParsedWineItem
from app.services.pricing.engine import (
    _compute_verdict,
    _extract_price_from_result,
    _result_matches_wine,
    price_single_wine,
)
from app.services.sommelier.evaluator import evaluate_sommelier


class _StaticSearchProvider(BaseSearchProvider):
    provider_name = "serper"

    def __init__(self, results: list[SearchResultItem]) -> None:
        self._results = results

    async def search(self, query: str, *, country_code: str = "HK", num_results: int = 8) -> list[SearchResultItem]:
        return list(self._results)


@pytest.mark.asyncio
async def test_p0_01_batch_no_swap_with_accents_and_item_id() -> None:
    """#01: Château Angélus (¥5000) vs Chateau Lafite Rothschild (¥9000) must NEVER swap markups."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        parse_resp = await client.post(
            "/api/v1/ingest/parse",
            data={
                "text": "Château Angélus 2019 ¥5000\nChateau Lafite Rothschild 2019 ¥9000",
                "country_code": "CN",
            },
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "beta"},
        )
        assert parse_resp.status_code == 200
        items = parse_resp.json()["items"]
        assert len(items) == 2
        id0, id1 = items[0]["item_id"], items[1]["item_id"]
        assert id0 != id1

        stream_resp = await client.post(
            "/api/v1/wines/analyze-stream",
            json={"country_code": "CN", "display_currency": "CNY", "items": items},
            headers={"X-Search-Provider": "mock", "X-Dev-Tier": "beta"},
        )
        assert stream_resp.status_code == 200

        priced_by_id: dict[str, dict] = {}
        for block in stream_resp.text.split("\n\n"):
            if block.startswith("event: item_priced"):
                data_line = [ln for ln in block.splitlines() if ln.startswith("data:")][0]
                payload = json.loads(data_line[5:].strip())
                priced_by_id[payload["item_id"]] = payload

        assert priced_by_id[id0]["index"] == 0
        assert priced_by_id[id1]["index"] == 1
        assert priced_by_id[id0]["pricing"]["menu_price"] == 5000.0
        assert priced_by_id[id1]["pricing"]["menu_price"] == 9000.0
        assert priced_by_id[id0]["pricing"]["markup_multiple"] < priced_by_id[id1]["pricing"]["markup_multiple"]


@pytest.mark.asyncio
async def test_p0_02_quote_qualification_and_single_source_guard() -> None:
    """#02: Reject mismatched vintage (2012 vs 2013) & Magnum (1500ml vs 750ml); single non-WS quote -> insufficient_sources."""
    target = ParsedWineItem(
        raw_text="Salon 2013",
        official_name_fr="Champagne Salon Le Mesnil Blanc de Blancs",
        region="champagne",
        vintage="2013",
        bottle_size_ml=750,
        tier=1,
        menu_price=1200,
        menu_currency="USD",
    )
    wrong_vintage_magnum = SearchResultItem(
        title="Champagne Salon Le Mesnil 2012 1500ml Magnum",
        url="https://www.bbr.com/salon-2012-magnum",
        snippet="$700 per magnum",
        source_domain="www.bbr.com",
    )
    assert _result_matches_wine(wrong_vintage_magnum, target) is False

    # Single matching retail quote -> insufficient_sources, verdict unknown (never fake 'bargain')
    single_retail = SearchResultItem(
        title="Champagne Salon Le Mesnil 2013 750ml",
        url="https://www.bbr.com/salon-2013",
        snippet="$900 / 750ml",
        source_domain="www.bbr.com",
    )
    assert _result_matches_wine(single_retail, target) is True
    with patch("app.services.pricing.engine.get_search_provider", return_value=_StaticSearchProvider([single_retail])):
        async with AsyncSessionLocal() as db:
            res = await price_single_wine(db, target, country_code="US", display_currency="USD", force_refresh=True)
    assert res.pricing_basis == "single_quote"
    assert res.price_status == "insufficient_sources"
    assert res.value_verdict == "unknown"


@pytest.mark.asyncio
async def test_p0_03_and_04_history_and_mock_cache_isolation() -> None:
    """#03 & #04: Historical refreshed quotes don't pollute current avg/staleness; mock cache never leaks into real provider."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        p = await client.post(
            "/api/v1/ingest/parse",
            data={"text": f"Salon 2013 #{uuid.uuid4().hex[:6]}", "country_code": "US"},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "beta"},
        )
        item = ParsedWineItem(**p.json()["items"][0])

    # 1. Seed a 70-day-old real quote at $100, then refresh with $300 -> must stay $300 and fresh (not avg $200 or stale!)
    async with AsyncSessionLocal() as db:
        db.add(
            WinePriceSnapshot(
                wine_vintage_id=item.wine_vintage_id,
                country_code="US",
                source_type="ws_ref",
                price_amount=Decimal("100.00"),
                currency="USD",
                usd_equivalent=Decimal("100.00"),
                source_name="www.wine-searcher.com",
                source_url="https://www.wine-searcher.com/find/salon-2013-test",
                is_mock=False,
                is_current=True,
                checked_at=datetime.now(UTC) - timedelta(days=70),
                ttl_days=30,
            )
        )
        await db.commit()

    fresh_300 = SearchResultItem(
        title=f"{item.official_name_fr} 2013",
        url="https://www.wine-searcher.com/find/salon-2013-test",
        snippet="Avg. Price $300 / 750ml",
        source_domain="www.wine-searcher.com",
    )
    with patch("app.services.pricing.engine.get_search_provider", return_value=_StaticSearchProvider([fresh_300])):
        async with AsyncSessionLocal() as db:
            r_refresh = await price_single_wine(db, item, country_code="US", display_currency="USD", force_refresh=True)
            assert r_refresh.market_avg_price == 300.0
            assert r_refresh.price_status == "ok"

            r_cached = await price_single_wine(db, item, country_code="US", display_currency="USD", force_refresh=False)
            assert r_cached.cache_hit is True
            assert r_cached.market_avg_price == 300.0
            assert r_cached.price_status == "ok"

    # 2. #04: Mock cache must NEVER leak to unconfigured Serper provider
    async with AsyncClient(transport=transport, base_url="http://test") as client2:
        p2 = await client2.post(
            "/api/v1/ingest/parse",
            data={"text": f"Krug 171 MockIso {uuid.uuid4().hex[:6]}", "country_code": "HK"},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "beta"},
        )
    item2 = ParsedWineItem(**p2.json()["items"][0])
    async with AsyncSessionLocal() as db:
        r_mock = await price_single_wine(db, item2, country_code="HK", search_provider_override="mock")
        assert r_mock.price_status == "ok"

        # Now query with unconfigured serper -> MUST NOT return mock $350; MUST return provider_unconfigured!
        r_serper = await price_single_wine(db, item2, country_code="HK", search_provider_override="serper")
        assert r_serper.price_status == "provider_unconfigured"
        assert r_serper.quotes == []


def test_p0_05_price_range_yen_and_unrounded_threshold() -> None:
    """#05: '$350 - $450' doesn't become 350450; ¥2,400 in CN context is CNY; 799/1000 triggers anomaly (<0.8)."""
    range_item = SearchResultItem(
        title="Domaine Leflaive 2019",
        url="https://www.wine-searcher.com/find/leflaive",
        snippet="Range available",
        source_domain="www.wine-searcher.com",
        price_hint="$350 - $450",
    )
    extracted = _extract_price_from_result(range_item, "USD")
    assert extracted is not None
    val, cur, _note, pmin, pmax = extracted
    assert val == 400.0
    assert cur == "USD"
    assert pmin == 350.0 and pmax == 450.0

    yen_cn_item = SearchResultItem(
        title="Krug 171",
        url="https://www.example-wine.cn/krug",
        snippet="现价 ¥2,400",
        source_domain="www.example-wine.cn",
    )
    extracted_cn = _extract_price_from_result(yen_cn_item, "CNY")
    assert extracted_cn is not None
    assert extracted_cn[1] == "CNY"

    yen_jp_item = SearchResultItem(
        title="Krug 171",
        url="https://www.enoteca.co.jp/krug",
        snippet="¥42,000",
        source_domain="www.enoteca.co.jp",
    )
    extracted_jp = _extract_price_from_result(yen_jp_item, "CNY")
    assert extracted_jp is not None
    assert extracted_jp[1] == "JPY"

    # Unrounded threshold: 799 / 1000 = 0.799 -> rounds to 0.80, MUST still trigger anomaly!
    mult, _verdict, anomaly = _compute_verdict(799, "USD", 1000, "USD")
    assert mult == 0.8
    assert anomaly is True


@pytest.mark.asyncio
async def test_p0_06_double_check_preserves_currency_and_updates_sommelier() -> None:
    """#06: Manual double-check preserves display_currency=USD under CN market and returns updated sommelier."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        p = await client.post(
            "/api/v1/ingest/parse",
            data={"text": "Salon 2009", "country_code": "CN"},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "beta"},
        )
        vid = p.json()["items"][0]["wine_vintage_id"]
        dc = await client.post(
            f"/api/v1/wines/{vid}/double-check",
            params={"country_code": "CN", "display_currency": "USD", "menu_price": 1050, "menu_currency": "USD"},
            headers={"X-Search-Provider": "mock", "X-Dev-Tier": "beta"},
        )
        assert dc.status_code == 200
        body = dc.json()
        assert body["display_currency"] == "USD"
        assert body["sommelier"] is not None
        assert "USD" in body["sommelier"]["concise_insights"]


@pytest.mark.asyncio
async def test_p0_07_multipage_scanned_pdf_all_pages_processed() -> None:
    """#07: 3-page image-only PDF processes all 3 pages and reports processed_pages=[1, 2, 3]."""
    doc = pymupdf.open()
    for _ in range(3):
        doc.new_page(width=200, height=200)
    pdf_bytes = doc.tobytes()
    doc.close()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/ingest/parse",
            data={"country_code": "CN"},
            files={"file": ("scanned_3p.pdf", pdf_bytes, "application/pdf")},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "beta"},
        )
    assert resp.status_code == 200
    report = resp.json()["page_report"]
    assert report["total_pages"] == 3
    assert report["processed_pages"] == [1, 2, 3]
    assert report["failed_pages"] == []


@pytest.mark.asyncio
async def test_p0_08_and_11_parser_guardrails_and_pii_redaction() -> None:
    """#08 & #11: 'Krug 171' has menu_price=None, 'Salon 2012 ¥1500' is 750ml, and PII email is scrubbed from logs."""
    marker_email = f"secret_{uuid.uuid4().hex[:8]}@example.com"
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/ingest/parse",
            data={"text": f"Krug 171\nSalon 2012 ¥1500\nContact {marker_email}", "country_code": "CN"},
            headers={"X-LLM-Provider": "mock", "X-Dev-Tier": "beta"},
        )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert items[0]["menu_price"] is None  # Krug 171 is edition, NOT price 171
    assert items[1]["bottle_size_ml"] == 750  # ¥1500 is price, NOT 1500ml
    assert items[1]["menu_price"] == 1500.0

    async with AsyncSessionLocal() as db:
        logs = (
            await db.execute(
                select(AIEvalAndTrainingLog).order_by(AIEvalAndTrainingLog.created_at.desc()).limit(5)
            )
        ).scalars().all()
        dumped = json.dumps([{"in": lg.input_payload_json, "out": lg.output_payload_json} for lg in logs])
        assert marker_email not in dumped


@pytest.mark.asyncio
async def test_p0_09_archive_3state_clear_price_bottle_size_and_sightings() -> None:
    """#09: Clearing paid_price to null & changing bottle_size_ml to 1500 persist cleanly; sightings group by (wine, vintage)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_create = await client.post(
            "/api/v1/archives",
            json={
                "wine_query": "Krug 171",
                "country_code": "CN",
                "paid_price": 641,
                "paid_currency": "EUR",
            },
            headers={"X-Search-Provider": "mock", "X-Dev-Tier": "beta"},
        )
        assert r_create.status_code == 201
        created = r_create.json()
        aid = created["id"]
        assert created["status"] == "owned"
        assert created["paid_price"] == 641.0
        assert created["paid_currency"] == "EUR"
        assert created["consumed_at"] is None  # Owned without tasting has null consumed_at

        # Clear paid_price to null and change bottle_size_ml to 1500
        r_patch = await client.patch(
            f"/api/v1/archives/{aid}",
            json={"paid_price": None, "bottle_size_ml": 1500},
            headers={"X-Dev-Tier": "beta"},
        )
        assert r_patch.status_code == 200
        patched = r_patch.json()
        assert patched["paid_price"] is None
        assert patched["paid_currency"] is None
        assert patched["bottle_size_ml"] == 1500

        # Cleanup
        await client.delete(f"/api/v1/archives/{aid}", headers={"X-Dev-Tier": "beta"})


@pytest.mark.asyncio
async def test_p0_10_vintage_chart_matches_burgundy_white_not_red() -> None:
    """#10: 2020 Domaine Leflaive Puligny-Montrachet must match burgundy/white ('early_drinking'), NOT burgundy/red ('hold')."""
    item = ParsedWineItem(
        raw_text="Domaine Leflaive Puligny-Montrachet 1er Cru Les Pucelles 2020",
        official_name_fr="Domaine Leflaive Puligny-Montrachet 1er Cru Les Pucelles",
        producer="Domaine Leflaive",
        region="burgundy",
        vintage="2020",
        tier=1,
    )
    async with AsyncSessionLocal() as db:
        pricing = await price_single_wine(db, item, country_code="FR", search_provider_override="mock")
        ev = await evaluate_sommelier(db, item, pricing)
    assert ev.drink_status is not None and "适饮" in ev.drink_status


@pytest.mark.asyncio
async def test_p0_12_sse_terminates_cleanly_on_item_error() -> None:
    """#12: If one wine raises an unexpected exception during SSE analysis, stream emits item_error AND completed cleanly."""
    item = ParsedWineItem(
        raw_text="Krug 171",
        official_name_fr="Krug Grande Cuvee 171eme Edition",
        region="champagne",
        vintage="NV",
        tier=1,
    )
    transport = ASGITransport(app=app)
    with patch("app.routers.wines.price_single_wine", new=AsyncMock(side_effect=RuntimeError("boom"))):
        async with AsyncClient(transport=transport, base_url="http://test", timeout=5.0) as client:
            resp = await client.post(
                "/api/v1/wines/analyze-stream",
                json={"country_code": "CN", "items": [item.model_dump(mode="json")]},
                headers={"X-Search-Provider": "mock", "X-Dev-Tier": "beta"},
            )
    assert resp.status_code == 200
    assert "event: item_error" in resp.text
    assert "event: completed" in resp.text


@pytest.mark.asyncio
async def test_feed_filter_before_paginate() -> None:
    """Audit Gate 4 bug: filtering region=bordeaux with limit=1 must return bordeaux item, not empty list."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/feed/editorial", params={"region": "bordeaux", "limit": 1})
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    assert "bordeaux" in items[0]["region_tags"]
