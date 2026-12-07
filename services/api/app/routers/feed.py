from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EditorialFeedItem
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/feed", tags=["feed"])

STARTER_FEED = [
    {
        "region_tags": ["burgundy"],
        "category": "vintage_report",
        "title_cn": "2022 勃艮第红白装瓶后复评：丰沛果香下的罕见纯净张力",
        "summary_cn": "夜丘与伯恩丘核心名庄在装瓶后展现出超越预期的酸度骨架。多数一级园已具备早期亲和力，顶级特级园建议窖藏 8–15 年。",
        "source_name": "BIVB / Burghound Digest",
        "source_url": "https://www.bourgogne-wines.com/",
        "published_at": datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
    },
    {
        "region_tags": ["champagne"],
        "category": "critic",
        "title_cn": "2012 与 2013 年份香槟二级市场走势：大牌旗舰与顶流 RM 同步分化",
        "summary_cn": "2012 年份进入全面适饮期后在香港与伦敦拍卖行成交活跃，而 2013 晚熟古典年份因高酸度与晚除渣批次受到藏家持续追捧。",
        "source_name": "CIVC / Decanter",
        "source_url": "https://www.champagne.fr/",
        "published_at": datetime(2026, 11, 18, 12, 0, tzinfo=UTC),
    },
    {
        "region_tags": ["bordeaux"],
        "category": "news",
        "title_cn": "波尔多 2016 与 2019 适饮窗口更新：左岸名庄步入早期开放期",
        "summary_cn": "2019 年份凭借丝滑单宁与更高性价比成为餐厅酒单高频优选；2016 仍处巅峰结构期，开瓶建议提前醒酒 60–90 分钟。",
        "source_name": "Wine-Searcher News",
        "source_url": "https://www.wine-searcher.com/news",
        "published_at": datetime(2026, 11, 14, 15, 0, tzinfo=UTC),
    },
]


class EditorialFeedItemOut(BaseModel):
    id: str
    region_tags: list[str]
    category: str
    title_cn: str
    summary_cn: str
    source_name: str
    source_url: str
    published_at: str


@router.get("/editorial", response_model=list[EditorialFeedItemOut])
async def get_editorial_feed(
    region: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
) -> list[EditorialFeedItemOut]:
    rows = (
        await db.execute(
            select(EditorialFeedItem).order_by(EditorialFeedItem.published_at.desc()).limit(limit)
        )
    ).scalars().all()

    if not rows:
        for item in STARTER_FEED:
            db.add(EditorialFeedItem(**item))
        await db.commit()
        rows = (
            await db.execute(
                select(EditorialFeedItem).order_by(EditorialFeedItem.published_at.desc()).limit(limit)
            )
        ).scalars().all()

    result = [
        EditorialFeedItemOut(
            id=str(r.id),
            region_tags=list(r.region_tags or []),
            category=r.category,
            title_cn=r.title_cn,
            summary_cn=r.summary_cn,
            source_name=r.source_name,
            source_url=r.source_url,
            published_at=r.published_at.astimezone(UTC).isoformat(),
        )
        for r in rows
    ]
    if region:
        target = region.lower()
        result = [r for r in result if target in [t.lower() for t in r.region_tags]]
    return result
