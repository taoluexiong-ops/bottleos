import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_archive_crud_biodynamic_recalc_and_export() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Free user blocked from Archive
        r_free = await client.get("/api/v1/archives", headers={"X-Dev-Tier": "free"})
        assert r_free.status_code == 403

        # Beta user creates archive entry
        r_create = await client.post(
            "/api/v1/archives",
            json={
                "wine_query": "Krug 171",
                "country_code": "CN",
                "consumed_at": "2026-12-07T12:00:00Z",
                "paid_price": 2600,
                "paid_currency": "CNY",
                "user_rating": 96,
                "user_notes": "烤榛子与柑橘平衡极佳",
            },
            headers={"X-Dev-Tier": "beta"},
        )
        assert r_create.status_code == 201
        created = r_create.json()
        archive_id = created["id"]
        assert created["official_name_fr"] == "Krug Grande Cuvee 171eme Edition"
        assert created["biodynamic_day_type"] in ("fruit", "flower", "leaf", "root", "unfavorable")

        # Update consumed_at (+3 days -> new lunar sign) and rating
        r_patch = await client.patch(
            f"/api/v1/archives/{archive_id}",
            json={"consumed_at": "2026-12-10T12:00:00Z", "user_rating": 97},
            headers={"X-Dev-Tier": "beta"},
        )
        assert r_patch.status_code == 200
        patched = r_patch.json()
        assert patched["user_rating"] == 97
        assert patched["consumed_at"].startswith("2026-12-10")

        # List with filter
        r_list = await client.get(
            "/api/v1/archives",
            params={"region": "champagne"},
            headers={"X-Dev-Tier": "beta"},
        )
        assert r_list.status_code == 200
        assert any(i["id"] == archive_id for i in r_list.json())

        # Export CSV & JSON
        r_csv = await client.get(
            "/api/v1/archives/export?fmt=csv", headers={"X-Dev-Tier": "beta"}
        )
        assert r_csv.status_code == 200
        assert "official_name_fr" in r_csv.text

        # Delete
        r_del = await client.delete(
            f"/api/v1/archives/{archive_id}", headers={"X-Dev-Tier": "beta"}
        )
        assert r_del.status_code == 204


@pytest.mark.asyncio
async def test_editorial_feed_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/feed/editorial")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) >= 3
    assert all("title_cn" in i and "summary_cn" in i and "source_url" in i for i in items)
