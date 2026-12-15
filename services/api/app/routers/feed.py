from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EditorialFeedItem
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/feed", tags=["feed"])

STARTER_FEED = [
    {
        "region_tags": ["burgundy"],
        "category": "vintage_report",
        "title_cn": "2022 勃艮第红白装瓶后复评：丰沛果香下的罕见纯净张力",
        "title_tw": "2022 布根地紅白裝瓶後複評：豐沛果香下的罕見純淨張力",
        "title_en": "2022 Burgundy In-Bottle Review: Pure Tension Beneath Generous Fruit",
        "summary_cn": "夜丘与伯恩丘核心名庄在装瓶后展现出超越预期的酸度骨架。多数一级园已具备早期亲和力，顶级特级园建议窖藏 8–15 年。",
        "summary_tw": "夜丘與伯恩丘核心名莊在裝瓶後展現出超越預期的酸度骨架。多數一級園已具備早期親和力，頂級特級園建議窖藏 8–15 年。",
        "summary_en": "Top Côte de Nuits and Côte de Beaune domaines show striking freshness in bottle. Most 1er Crus are approachable early while Grand Crus merit 8–15 years.",
        "source_name": "BIVB / Burghound Digest",
        "source_url": "https://www.bourgogne-wines.com/",
        "published_at": datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
    },
    {
        "region_tags": ["champagne"],
        "category": "critic",
        "title_cn": "2012 与 2013 年份香槟二级市场走势：大牌旗舰与顶流 RM 同步分化",
        "title_tw": "2012 與 2013 年份香檳二級市場走勢：大牌旗艦與頂流 RM 同步分化",
        "title_en": "2012 vs 2013 Vintage Champagne Secondary Market Divergence",
        "summary_cn": "2012 年份进入全面适饮期后在香港与伦敦拍卖行成交活跃，而 2013 晚熟古典年份因高酸度与晚除渣批次受到藏家持续追捧。",
        "summary_tw": "2012 年份進入全面適飲期後在香港與倫敦拍賣行成交活躍，而 2013 晚熟古典年份因高酸度與晚除渣批次受到藏家持續追捧。",
        "summary_en": "2012 trades actively in Hong Kong and London auctions as it enters peak drinking, while late-harvest 2013 gains collector demand for razor-sharp acidity.",
        "source_name": "CIVC / Decanter",
        "source_url": "https://www.champagne.fr/",
        "published_at": datetime(2026, 11, 18, 12, 0, tzinfo=UTC),
    },
    {
        "region_tags": ["bordeaux"],
        "category": "news",
        "title_cn": "波尔多 2016 与 2019 适饮窗口更新：左岸名庄步入早期开放期",
        "title_tw": "波爾多 2016 與 2019 適飲視窗更新：左岸名莊步入早期開放期",
        "title_en": "Bordeaux 2016 & 2019 Drinking Windows: Left Bank Classified Growths Opening",
        "summary_cn": "2019 年份凭借丝滑单宁与更高性价比成为餐厅酒单高频优选；2016 仍处巅峰结构期，开瓶建议提前醒酒 60–90 分钟。",
        "summary_tw": "2019 年份憑藉絲滑單寧與更高性價比成為餐廳酒單高頻優選；2016 仍處巔峰結構期，開瓶建議提前醒酒 60–90 分鐘。",
        "summary_en": "2019 delivers plush tannins and strong restaurant list value; 2016 remains monumental and benefits from a 60–90 minute decant.",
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
    title_tw: str | None = None
    title_en: str | None = None
    summary_cn: str
    summary_tw: str | None = None
    summary_en: str | None = None
    key_points: list[str] = []
    body_paragraphs: list[str] = []
    source_name: str
    source_url: str
    published_at: str


@router.get("/editorial", response_model=list[EditorialFeedItemOut])
async def get_editorial_feed(
    region: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> list[EditorialFeedItemOut]:
    # Seed starter rows only when table is completely empty
    total_count = (await db.execute(select(func.count(EditorialFeedItem.id)))).scalar_one()
    if total_count == 0:
        for item in STARTER_FEED:
            db.add(EditorialFeedItem(**item))
        await db.commit()

    # Filter by region in SQL BEFORE applying offset/limit (fixes 12-12 audit filter-after-limit bug!)
    stmt = select(EditorialFeedItem)
    if region and region.lower() != "all":
        stmt = stmt.where(EditorialFeedItem.region_tags.contains([region.lower()]))
    stmt = stmt.order_by(EditorialFeedItem.published_at.desc()).offset(offset).limit(limit)

    rows = (await db.execute(stmt)).scalars().all()
    return [
        EditorialFeedItemOut(
            id=str(r.id),
            region_tags=list(r.region_tags or []),
            category=r.category,
            title_cn=r.title_cn,
            title_tw=r.title_tw,
            title_en=r.title_en,
            summary_cn=r.summary_cn,
            summary_tw=r.summary_tw,
            summary_en=r.summary_en,
            key_points=list(r.key_points_json or []),
            body_paragraphs=list(r.body_paragraphs_json or []),
            source_name=r.source_name,
            source_url=r.source_url,
            published_at=r.published_at.astimezone(UTC).isoformat(),
        )
        for r in rows
    ]
