"""Seed reference vintage charts for Burgundy, Bordeaux, and Champagne (1996-2024)."""

import asyncio

from sqlalchemy.dialects.postgresql import insert

from app.db.models import VintageChart
from app.db.session import AsyncSessionLocal

VINTAGE_SEED: list[tuple[str, str, int, int, str, str]] = [
    # Burgundy Red (Cote de Nuits / Cote de Beaune)
    ("burgundy", "red", 2023, 93, "丰产且清新通透，果香甜美易饮，单宁细腻", "early_drinking"),
    ("burgundy", "red", 2022, 95, "阳光充沛而酸度平衡，浓郁丝滑，极具亲和力与陈年潜力", "early_drinking"),
    ("burgundy", "red", 2021, 91, "春季霜冻减产，古典凉爽风格，高酸度与精妙花香", "early_drinking"),
    ("burgundy", "red", 2020, 96, "深邃浓缩且伴随惊人张力，现代经典大年，需耐心陈年", "hold"),
    ("burgundy", "red", 2019, 97, "天选大年，成熟度与纯净酸度完美融合，顶流名庄极具收藏价值", "early_drinking"),
    ("burgundy", "red", 2018, 92, "温暖丰腴、深色果味主导，名庄挑地块表现差异较大", "early_drinking"),
    ("burgundy", "red", 2017, 92, "灵动优雅、早熟迷人，当下开瓶极具愉悦感", "peak"),
    ("burgundy", "red", 2016, 95, "霜冻减产造就极高浓缩度与纯净度，结构紧致经典", "early_drinking"),
    ("burgundy", "red", 2015, 96, "丰满宏大、力量感十足，夜丘顶级园步入适饮窗口", "early_drinking"),
    ("burgundy", "red", 2014, 91, "古典爽脆、红果鲜活，目前正值适饮期", "peak"),
    ("burgundy", "red", 2012, 94, "低产浓缩、骨架硬朗，步入巅峰表现期", "peak"),
    ("burgundy", "red", 2010, 97, "世纪经典凉爽大年，张力、复杂性与陈年力皆属顶尖", "peak"),
    ("burgundy", "red", 2009, 95, "圆润丝滑、丰盛迷人，当前正值黄金巅峰", "peak"),
    ("burgundy", "red", 2005, 97, "传奇结构大年，历经二十年陈酿终于全面绽放", "peak"),
    # Burgundy White (Cote de Beaune / Chablis)
    ("burgundy", "white", 2023, 93, "明亮通透、柑橘与白花香气活跃，性价比突出", "early_drinking"),
    ("burgundy", "white", 2022, 95, "丰沛饱满又不失矿物张力，近十年最讨喜的白勃艮第年份之一", "early_drinking"),
    ("burgundy", "white", 2021, 92, "极高酸度与经典冷凉矿物感，产量稀缺", "early_drinking"),
    ("burgundy", "white", 2020, 96, "惊人的精准度与咸鲜张力，特级园与一级园表现卓越", "early_drinking"),
    ("burgundy", "white", 2019, 95, "浓缩饱满、酸度支撑极佳，极具陈年潜力", "early_drinking"),
    ("burgundy", "white", 2017, 94, "经典清爽、线条利落，当下正值黄金适饮期", "peak"),
    ("burgundy", "white", 2014, 96, "现代白勃艮第标杆年份，极致矿物感与活力的巅峰", "peak"),
    # Bordeaux Left Bank
    ("bordeaux", "left_bank", 2022, 97, "极旱炎热却出奇清新，单宁天鹅绒般细腻，历史级大年", "hold"),
    ("bordeaux", "left_bank", 2020, 96, "深邃平衡、精准优雅，名庄结构宏大", "hold"),
    ("bordeaux", "left_bank", 2019, 96, "华丽大方、果香奔放且单宁柔顺，性价比极佳的大年", "early_drinking"),
    ("bordeaux", "left_bank", 2018, 95, "宏大浓郁、高酒精度与厚实单宁，需时间柔化", "hold"),
    ("bordeaux", "left_bank", 2016, 98, "现代左岸巅峰标杆，精准度、深度与陈年潜力无与伦比", "early_drinking"),
    ("bordeaux", "left_bank", 2015, 94, "玛歌与佩萨克表现尤为惊艳，丝滑迷人", "early_drinking"),
    ("bordeaux", "left_bank", 2010, 98, "古典力量型世纪大年，结构如钢铁般宏伟，渐入佳境", "peak"),
    ("bordeaux", "left_bank", 2009, 97, "奢华丰盛、成熟甘美，当下即可享受巅峰魅力", "peak"),
    ("bordeaux", "left_bank", 2005, 96, "经典平衡大年，进入完全成熟巅峰", "peak"),
    ("bordeaux", "left_bank", 2000, 97, "千禧传奇年份，顶级名庄正处壮年巅峰", "peak"),
    # Bordeaux Right Bank
    ("bordeaux", "right_bank", 2022, 97, "石灰岩高地表现神级，丰腴与清新共存", "hold"),
    ("bordeaux", "right_bank", 2020, 96, "浓郁深邃、蓝莓与松露气息突出", "hold"),
    ("bordeaux", "right_bank", 2019, 96, "丝滑饱满、极具诱惑力", "early_drinking"),
    ("bordeaux", "right_bank", 2016, 97, "罕见的清新张力与天鹅绒单宁", "early_drinking"),
    ("bordeaux", "right_bank", 2015, 96, "波美侯与圣埃美隆大年，华丽丰润", "early_drinking"),
    ("bordeaux", "right_bank", 2010, 97, "高酸度支撑下的极高浓缩度，正步入巅峰", "peak"),
    ("bordeaux", "right_bank", 2009, 96, "丰腴迷人，当前极为适饮", "peak"),
    # Champagne
    ("champagne", "vintage", 2019, 95, "成熟丰沛且酸度明快，众多名庄与小农宣布年份款", "hold"),
    ("champagne", "vintage", 2018, 92, "丰收温暖年份，风格圆润易饮", "early_drinking"),
    ("champagne", "vintage", 2015, 93, "浓郁成熟、骨架有力，黑皮诺表现突出", "early_drinking"),
    ("champagne", "vintage", 2014, 93, "精准清爽、白中白表现尤为亮眼", "early_drinking"),
    ("champagne", "vintage", 2013, 95, "晚熟古典年份，高酸度与极致细腻度，大牌旗舰表现极佳", "early_drinking"),
    ("champagne", "vintage", 2012, 97, "公认超级大年，浓郁度与张力兼具，大牌与小农全面开花", "peak"),
    ("champagne", "vintage", 2008, 99, "世纪传奇年份，刀锋般酸度与无尽陈年潜力，刚步入黄金期", "peak"),
    ("champagne", "vintage", 2006, 93, "丰满慷慨、奶油烤面包风味迷人，当下正值巅峰", "peak"),
    ("champagne", "vintage", 2004, 94, "优雅轻盈、精准通透，正值适饮巅峰", "peak"),
    ("champagne", "vintage", 2002, 97, "经典全能大年，复杂度与活力完美绽放", "peak"),
    ("champagne", "vintage", 1996, 96, "超高酸度传奇年份，保存完好者风华绝代", "mature"),
]


async def main() -> None:
    async with AsyncSessionLocal() as session:
        for region, sub_category, vintage, score, notes, status in VINTAGE_SEED:
            stmt = (
                insert(VintageChart)
                .values(
                    region=region,
                    sub_category=sub_category,
                    vintage=vintage,
                    score=score,
                    weather_notes=notes,
                    drink_status=status,
                )
                .on_conflict_do_update(
                    index_elements=["region", "sub_category", "vintage"],
                    set_={
                        "score": score,
                        "weather_notes": notes,
                        "drink_status": status,
                    },
                )
            )
            await session.execute(stmt)
        await session.commit()
    print(f"Seeded {len(VINTAGE_SEED)} vintage chart entries.")


if __name__ == "__main__":
    asyncio.run(main())
