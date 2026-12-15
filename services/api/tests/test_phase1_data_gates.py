"""Phase 1 integration verification: Gate 5A (FX), Gate 5B (Catalog/Bio/Vintage), Gate 4 (RSS), Gate 3 (INAO SVGs)."""

import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.db.models import BiodynamicSchedule, EditorialFeedItem, FxRateCache, VintageChart, Wine, WineAlias
from app.db.session import AsyncSessionLocal
from app.main import app


@pytest.mark.asyncio
async def test_gate_5a_live_fx_endpoint_and_db_cache() -> None:
    async with AsyncSessionLocal() as db:
        fx_count = (await db.execute(select(func.count(FxRateCache.currency)))).scalar_one()
    assert fx_count == 8

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/wines/fx-rates")
    assert resp.status_code == 200
    body = resp.json()
    assert body["base"] == "USD"
    assert body["source"] == "frankfurter"
    assert set(body["rates"].keys()) == {"USD", "CNY", "HKD", "GBP", "EUR", "CHF", "JPY", "SGD"}


@pytest.mark.asyncio
async def test_gate_5b_canonical_catalog_biodynamic_and_vintage_charts() -> None:
    async with AsyncSessionLocal() as db:
        wine_cnt = (await db.execute(select(func.count(Wine.id)))).scalar_one()
        alias_cnt = (await db.execute(select(func.count(WineAlias.id)))).scalar_one()
        bio_cnt = (await db.execute(select(func.count(BiodynamicSchedule.id)))).scalar_one()
        vc_cnt = (await db.execute(select(func.count(VintageChart.id)))).scalar_one()
    assert wine_cnt >= 70
    assert alias_cnt >= 150
    assert bio_cnt >= 1000
    assert vc_cnt >= 49


@pytest.mark.asyncio
async def test_gate_4_live_editorial_feed_populated_across_regions() -> None:
    async with AsyncSessionLocal() as db:
        feed_cnt = (await db.execute(select(func.count(EditorialFeedItem.id)))).scalar_one()
    assert feed_cnt >= 30

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for reg in ("burgundy", "bordeaux", "champagne"):
            resp = await client.get("/api/v1/feed/editorial", params={"region": reg, "limit": 5})
            assert resp.status_code == 200
            items = resp.json()
            assert len(items) >= 1, f"Expected live articles for region={reg}"
            assert all(reg in i["region_tags"] for i in items)


def test_gate_3_inao_official_terroir_svgs_and_manifest() -> None:
    out_dir = Path(__file__).resolve().parent.parent / "app" / "static" / "terroir_maps"
    manifest_path = out_dir / "manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["dataset_id"] == "5aaf6b7ec751df67b0d7a87f"
    assert manifest["maps_generated"] == 10
    for entry in manifest["maps"]:
        for theme in ("light", "dark"):
            svg_path = out_dir / entry["files"][theme]
            assert svg_path.exists()
            svg_text = svg_path.read_text(encoding="utf-8")
            assert "<svg " in svg_text and "Source: INAO" in svg_text and "<path " in svg_text
