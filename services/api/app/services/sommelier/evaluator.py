from datetime import UTC, datetime

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BiodynamicSchedule, VintageChart
from app.schemas.wine import ParsedWineItem, SommelierEvaluation, WinePricingResult

DRINK_STATUS_CN: dict[str, str] = {
    "hold": "尚年轻 · 建议陈年或长时醒酒",
    "early_drinking": "进入适饮窗口 · 醒酒后表现佳",
    "peak": "黄金适饮巅峰",
    "mature": "完全成熟 · 建议轻柔侍酒",
}

BIODYNAMIC_SOMMELIER_HINTS: dict[str, str] = {
    "fruit": "今日为果日，果香与结构表现理想，可直接开瓶享受。",
    "flower": "今日为花日，芳香型白葡萄酒与白中白香槟表现尤为绽放。",
    "leaf": "今日为叶日，矿物与草本感略显，建议适当延长醒酒 20–30 分钟。",
    "root": "今日为根日，酒体可能略显紧闭，建议提前醒酒或优先选择成熟年份。",
    "unfavorable": "今日逢天象节点日，如非必开，顶级老年份可优先考虑果日或花日。",
}


async def evaluate_sommelier(
    db: AsyncSession,
    item: ParsedWineItem,
    pricing: WinePricingResult,
) -> SommelierEvaluation:
    """
    Layer 3 Sommelier evaluation following PRD weighting:
    (Value/Markup + Vintage & Drinking Window + Critic/Terroir) > Biodynamic reference.
    """
    vintage_score: int | None = None
    drink_status: str | None = None
    weather_notes: str | None = None

    if item.vintage.isdigit() and item.region in ("burgundy", "bordeaux", "champagne"):
        row = (
            await db.execute(
                select(VintageChart)
                .where(
                    and_(
                        VintageChart.region == item.region,
                        VintageChart.vintage == int(item.vintage),
                    )
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if row:
            vintage_score = row.score
            drink_status = DRINK_STATUS_CN.get(row.drink_status, row.drink_status)
            weather_notes = row.weather_notes

    # Lookup current Biodynamic day type (auxiliary reference only)
    now_utc = datetime.now(UTC)
    bio_row = (
        await db.execute(
            select(BiodynamicSchedule)
            .where(
                and_(
                    BiodynamicSchedule.start_time_utc <= now_utc,
                    BiodynamicSchedule.end_time_utc > now_utc,
                )
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    bio_type = bio_row.day_type if bio_row else "fruit"
    bio_note = BIODYNAMIC_SOMMELIER_HINTS.get(bio_type, BIODYNAMIC_SOMMELIER_HINTS["fruit"])

    # Compute composite ranking score (0-100): Value (45%) + Vintage (35%) + Tier (15%) + Bio (5%)
    value_component = 60.0
    if pricing.markup_multiple is not None:
        if pricing.markup_multiple <= 1.3:
            value_component = 96.0
        elif pricing.markup_multiple <= 1.8:
            value_component = 84.0
        elif pricing.markup_multiple <= 2.5:
            value_component = 68.0
        else:
            value_component = 42.0

    vintage_component = float(vintage_score) if vintage_score is not None else 88.0
    tier_component = {1: 95.0, 2: 85.0, 3: 72.0}.get(item.tier, 80.0)
    bio_component = 90.0 if bio_type in ("fruit", "flower") else 70.0
    composite = round(
        value_component * 0.45
        + vintage_component * 0.35
        + tier_component * 0.15
        + bio_component * 0.05,
        1,
    )

    # Concise editorial insights (2-3 crisp sentences)
    parts: list[str] = []
    if weather_notes:
        parts.append(f"{item.vintage} 年份特点：{weather_notes}。")
    if pricing.markup_multiple is not None:
        parts.append(
            f"当前酒单倍率约 {pricing.markup_multiple}x（市场参考均价 {pricing.display_currency} {pricing.market_avg_price}），"
            + ("属于酒单高性价比优选。" if pricing.value_verdict == "bargain" else "处于常见餐厅加价区间。" if pricing.value_verdict == "fair" else "溢价偏高，建议对比同产区其他年份。")
        )
    elif pricing.price_status == "no_public_price":
        parts.append("公网暂无足够公开报价，建议结合酒庄与年份稀缺度综合判断。")

    if not parts:
        parts.append(f"{item.official_name_fr} 为典型精品产区酒款，建议关注侍酒温度与醒酒节奏。")

    if item.region == "champagne":
        pairing = "建议 9–11°C 白酒杯侍酒，适配生蚝、刺身、白肉或干酪。"
    elif item.region == "bordeaux":
        pairing = "建议 16–18°C 侍酒，年轻大年提前瓶醒/换瓶 60–90 分钟，适配牛排与烤羊排。"
    else:
        pairing = "建议 14–16°C 大肚杯侍酒，提前透气 30–45 分钟，适配禽类、菌菇与精致法餐。"

    return SommelierEvaluation(
        wine_vintage_id=item.wine_vintage_id,
        official_name_fr=item.official_name_fr,
        vintage=item.vintage,
        vintage_score=vintage_score,
        drink_status=drink_status,
        concise_insights=" ".join(parts),
        pairing_and_decant=pairing,
        biodynamic_note=bio_note,
        composite_score=composite,
    )
