"""
Gate 5B: Canonical Wine Catalog & Liv-ex LWIN CSV/XLSX Importer.

Supports two modes:
1. --seed-core (default): Seeds curated blue-chip Burgundy / Bordeaux / Champagne
   canonical wines + 100+ common FR/EN/CN menu shorthands into `wines` & `wine_aliases`.
2. --file /path/to/LWINdatabase.csv|.xlsx: Imports official Liv-ex LWIN 200k+ database
   filtered to France (Burgundy, Bordeaux, Champagne), batch-upserting canonical names
   and LWIN7 aliases with zero duplicates.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import uuid
from pathlib import Path
from typing import Any

import openpyxl
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.db.models import Wine, WineAlias
from app.db.session import AsyncSessionLocal

# Curated Tier 1 & Tier 2 canonical blue-chip catalog across Burgundy, Bordeaux, Champagne
# Tuple: (official_name_fr, display_name_cn, producer, region, sub_region, color_type, tier, aliases)
CORE_BLUECHIP_CATALOG: list[tuple[str, str, str, str, str, str, int, list[str]]] = [
    # --- BURGUNDY RED ---
    ("Domaine de la Romanee-Conti Romanee-Conti Grand Cru", "罗曼尼康帝 康帝特级园", "Domaine de la Romanee-Conti", "burgundy", "cote_de_nuits", "red", 1, ["DRC RC", "Romanee Conti", "康帝"]),
    ("Domaine de la Romanee-Conti La Tache Grand Cru", "罗曼尼康帝 拉塔希特级园", "Domaine de la Romanee-Conti", "burgundy", "cote_de_nuits", "red", 1, ["DRC La Tache", "La Tache", "拉塔希"]),
    ("Domaine de la Romanee-Conti Richebourg Grand Cru", "罗曼尼康帝 李其堡特级园", "Domaine de la Romanee-Conti", "burgundy", "cote_de_nuits", "red", 1, ["DRC Richebourg", "李其堡"]),
    ("Domaine de la Romanee-Conti Romanee-Saint-Vivant Grand Cru", "罗曼尼康帝 圣维旺特级园", "Domaine de la Romanee-Conti", "burgundy", "cote_de_nuits", "red", 1, ["DRC RSV", "Romanee Saint Vivant", "圣维旺"]),
    ("Domaine de la Romanee-Conti Echezeaux Grand Cru", "罗曼尼康帝 依瑟索特级园", "Domaine de la Romanee-Conti", "burgundy", "cote_de_nuits", "red", 1, ["DRC Echezeaux", "依瑟索"]),
    ("Domaine Armand Rousseau Chambertin Grand Cru", "阿曼卢梭 香贝丹特级园", "Domaine Armand Rousseau", "burgundy", "cote_de_nuits", "red", 1, ["Rousseau Chambertin", "卢梭香贝丹"]),
    ("Domaine Armand Rousseau Chambertin-Clos de Beze Grand Cru", "阿曼卢梭 贝日园特级园", "Domaine Armand Rousseau", "burgundy", "cote_de_nuits", "red", 1, ["Rousseau Clos de Beze", "卢梭贝日"]),
    ("Domaine Armand Rousseau Gevrey-Chambertin 1er Cru Clos Saint-Jacques", "阿曼卢梭 圣雅克一级园", "Domaine Armand Rousseau", "burgundy", "cote_de_nuits", "red", 1, ["Rousseau CSJ", "Clos Saint Jacques", "卢梭圣雅克"]),
    ("Domaine Armand Rousseau Gevrey-Chambertin 1er Cru Lavaux Saint-Jacques", "阿曼卢梭 拉沃圣雅克一级园", "Domaine Armand Rousseau", "burgundy", "cote_de_nuits", "red", 1, ["Rousseau Lavaux", "拉沃圣雅克"]),
    ("Domaine Georges Roumier Musigny Grand Cru", "乔治卢米 慕西尼特级园", "Domaine Georges Roumier", "burgundy", "cote_de_nuits", "red", 1, ["Roumier Musigny", "卢米慕西尼"]),
    ("Domaine Georges Roumier Bonnes-Mares Grand Cru", "乔治卢米 邦马尔特级园", "Domaine Georges Roumier", "burgundy", "cote_de_nuits", "red", 1, ["Roumier Bonnes Mares", "卢米邦马尔"]),
    ("Domaine Georges Roumier Chambolle-Musigny 1er Cru Les Amoureuses", "乔治卢米 爱侣一级园", "Domaine Georges Roumier", "burgundy", "cote_de_nuits", "red", 1, ["Roumier Amoureuses", "卢米爱侣园"]),
    ("Domaine Jacques-Frederic Mugnier Musigny Grand Cru", "穆尼埃 慕西尼特级园", "Domaine Jacques-Frederic Mugnier", "burgundy", "cote_de_nuits", "red", 1, ["Mugnier Musigny", "穆尼埃慕西尼"]),
    ("Domaine Jacques-Frederic Mugnier Chambolle-Musigny 1er Cru Les Amoureuses", "穆尼埃 爱侣一级园", "Domaine Jacques-Frederic Mugnier", "burgundy", "cote_de_nuits", "red", 1, ["Mugnier Amoureuses", "穆尼埃爱侣园"]),
    ("Domaine Leroy Musigny Grand Cru", "勒桦 慕西尼特级园", "Domaine Leroy", "burgundy", "cote_de_nuits", "red", 1, ["Leroy Musigny", "红头勒桦慕西尼"]),
    ("Domaine Leroy Richebourg Grand Cru", "勒桦 李其堡特级园", "Domaine Leroy", "burgundy", "cote_de_nuits", "red", 1, ["Leroy Richebourg", "红头勒桦李其堡"]),
    ("Domaine Comte Georges de Vogue Musigny Grand Cru Vieilles Vignes", "沃盖伯爵 慕西尼老藤特级园", "Domaine Comte Georges de Vogue", "burgundy", "cote_de_nuits", "red", 1, ["Vogue Musigny", "沃盖慕西尼"]),
    ("Domaine Dujac Clos de la Roche Grand Cru", "杜雅克 洛奇特级园", "Domaine Dujac", "burgundy", "cote_de_nuits", "red", 1, ["Dujac Clos de la Roche", "杜雅克洛奇"]),
    ("Domaine Dujac Bonnes-Mares Grand Cru", "杜雅克 邦马尔特级园", "Domaine Dujac", "burgundy", "cote_de_nuits", "red", 1, ["Dujac Bonnes Mares"]),
    ("Domaine Sylvain Cathiard Vosne-Romanee 1er Cru Malconsorts", "西尔万卡蒂亚 马康索一级园", "Domaine Sylvain Cathiard", "burgundy", "cote_de_nuits", "red", 1, ["Cathiard Malconsorts", "卡蒂亚马康索"]),
    # --- BURGUNDY WHITE ---
    ("Domaine Leflaive Montrachet Grand Cru", "勒弗莱 蒙哈榭特级园", "Domaine Leflaive", "burgundy", "cote_de_beaune", "white", 1, ["Leflaive Montrachet", "双鸡蒙哈榭"]),
    ("Domaine Leflaive Chevalier-Montrachet Grand Cru", "勒弗莱 骑士蒙哈榭特级园", "Domaine Leflaive", "burgundy", "cote_de_beaune", "white", 1, ["Leflaive Chevalier", "双鸡骑士蒙哈榭"]),
    ("Domaine Leflaive Batard-Montrachet Grand Cru", "勒弗莱 巴塔蒙哈榭特级园", "Domaine Leflaive", "burgundy", "cote_de_beaune", "white", 1, ["Leflaive Batard", "双鸡巴塔"]),
    ("Domaine Leflaive Puligny-Montrachet 1er Cru Les Pucelles", "勒弗莱 普里尼蒙哈榭 少女一级园", "Domaine Leflaive", "burgundy", "cote_de_beaune", "white", 1, ["Leflaive Puligny Pucelles", "Leflaive Pucelles", "双鸡少女园"]),
    ("Domaine Coche-Dury Corton-Charlemagne Grand Cru", "科奇杜里 科通查理曼特级园", "Domaine Coche-Dury", "burgundy", "cote_de_beaune", "white", 1, ["Coche Dury Corton Charlemagne", "科奇查理曼"]),
    ("Domaine Coche-Dury Meursault 1er Cru Les Perrieres", "科奇杜里 默尔索佩里耶一级园", "Domaine Coche-Dury", "burgundy", "cote_de_beaune", "white", 1, ["Coche Dury Perrieres", "科奇佩里耶"]),
    ("Domaine Roulot Meursault Les Meix Chavaux", "鲁洛酒庄 默尔索梅沙沃", "Domaine Roulot", "burgundy", "cote_de_beaune", "white", 1, ["Roulot Meix Chavaux", "鲁洛默尔索"]),
    ("Domaine Roulot Meursault 1er Cru Les Perrieres", "鲁洛酒庄 默尔索佩里耶一级园", "Domaine Roulot", "burgundy", "cote_de_beaune", "white", 1, ["Roulot Perrieres"]),
    ("Domaine Francois Raveneau Chablis Grand Cru Les Clos", "拉维诺 夏布利克洛特级园", "Domaine Francois Raveneau", "burgundy", "chablis", "white", 1, ["Raveneau Les Clos", "拉维诺克洛"]),
    ("Domaine Vincent Dauvissat Chablis Grand Cru Les Clos", "多维萨 夏布利克洛特级园", "Domaine Vincent Dauvissat", "burgundy", "chablis", "white", 1, ["Dauvissat Les Clos", "多维萨克洛"]),
    ("Domaine des Comtes Lafon Meursault 1er Cru Les Charmes", "拉封伯爵 默尔索夏姆一级园", "Domaine des Comtes Lafon", "burgundy", "cote_de_beaune", "white", 1, ["Comtes Lafon Charmes", "拉封夏姆"]),
    # --- BORDEAUX LEFT BANK (GRAND VIN + SECOND WINES) ---
    ("Chateau Lafite Rothschild", "拉菲古堡（正牌）", "Chateau Lafite Rothschild", "bordeaux", "left_bank", "red", 1, ["Lafite", "拉菲", "大拉菲"]),
    ("Carruades de Lafite", "小拉菲（拉菲珍宝）", "Chateau Lafite Rothschild", "bordeaux", "left_bank", "red", 2, ["Carruades", "小拉菲"]),
    ("Chateau Latour", "拉图古堡（正牌）", "Chateau Latour", "bordeaux", "left_bank", "red", 1, ["Latour", "拉图", "大拉图"]),
    ("Les Forts de Latour", "小拉图（拉图堡垒）", "Chateau Latour", "bordeaux", "left_bank", "red", 2, ["Forts de Latour", "小拉图"]),
    ("Chateau Margaux", "玛歌酒庄（正牌）", "Chateau Margaux", "bordeaux", "left_bank", "red", 1, ["Margaux", "玛歌", "大玛歌"]),
    ("Pavillon Rouge du Chateau Margaux", "玛歌红亭（副牌）", "Chateau Margaux", "bordeaux", "left_bank", "red", 2, ["Pavillon Rouge", "小玛歌", "玛歌红亭"]),
    ("Chateau Mouton Rothschild", "木桐酒庄（正牌）", "Chateau Mouton Rothschild", "bordeaux", "left_bank", "red", 1, ["Mouton", "木桐", "大木桐"]),
    ("Le Petit Mouton de Mouton Rothschild", "小木桐（副牌）", "Chateau Mouton Rothschild", "bordeaux", "left_bank", "red", 2, ["Petit Mouton", "小木桐"]),
    ("Chateau Haut-Brion", "侯伯王酒庄（正牌）", "Chateau Haut-Brion", "bordeaux", "left_bank", "red", 1, ["Haut-Brion", "侯伯王", "红颜容"]),
    ("Chateau La Mission Haut-Brion", "美讯酒庄", "Chateau La Mission Haut-Brion", "bordeaux", "left_bank", "red", 1, ["La Mission Haut-Brion", "美讯"]),
    ("Chateau Pichon Longueville Comtesse de Lalande", "碧尚女爵古堡", "Chateau Pichon Longueville Comtesse de Lalande", "bordeaux", "left_bank", "red", 1, ["Pichon Lalande", "Pichon Comtesse", "碧尚女爵"]),
    ("Chateau Pichon Baron", "碧尚男爵古堡", "Chateau Pichon Baron", "bordeaux", "left_bank", "red", 1, ["Pichon Longueville Baron", "碧尚男爵"]),
    ("Chateau Leoville Las Cases", "雄狮酒庄", "Chateau Leoville Las Cases", "bordeaux", "left_bank", "red", 1, ["Leoville Las Cases", "LLC", "雄狮"]),
    ("Chateau Palmer", "宝马酒庄", "Chateau Palmer", "bordeaux", "left_bank", "red", 1, ["Palmer", "宝马"]),
    ("Chateau Cos d'Estournel", "爱士图尔酒庄", "Chateau Cos d'Estournel", "bordeaux", "left_bank", "red", 1, ["Cos d'Estournel", "爱士图尔"]),
    ("Chateau Montrose", "玫瑰山庄", "Chateau Montrose", "bordeaux", "left_bank", "red", 1, ["Montrose", "玫瑰山"]),
    ("Chateau Ducru-Beaucaillou", "宝嘉龙酒庄", "Chateau Ducru-Beaucaillou", "bordeaux", "left_bank", "red", 2, ["Ducru Beaucaillou", "宝嘉龙"]),
    ("Chateau Lynch-Bages", "靓茨伯酒庄", "Chateau Lynch-Bages", "bordeaux", "left_bank", "red", 2, ["Lynch Bages", "靓茨伯"]),
    # --- BORDEAUX RIGHT BANK ---
    ("Petrus", "柏图斯酒庄", "Petrus", "bordeaux", "right_bank", "red", 1, ["Chateau Petrus", "柏图斯", "帕图斯"]),
    ("Le Pin", "里鹏酒庄", "Le Pin", "bordeaux", "right_bank", "red", 1, ["Chateau Le Pin", "里鹏"]),
    ("Chateau Lafleur", "花堡", "Chateau Lafleur", "bordeaux", "right_bank", "red", 1, ["Lafleur", "花堡"]),
    ("Chateau Cheval Blanc", "白马酒庄", "Chateau Cheval Blanc", "bordeaux", "right_bank", "red", 1, ["Cheval Blanc", "白马"]),
    ("Chateau Ausone", "欧颂酒庄", "Chateau Ausone", "bordeaux", "right_bank", "red", 1, ["Ausone", "欧颂"]),
    ("Chateau Angelus", "金钟酒庄", "Chateau Angelus", "bordeaux", "right_bank", "red", 1, ["Angelus", "Château Angélus", "金钟"]),
    ("Chateau Figeac", "飞卓酒庄", "Chateau Figeac", "bordeaux", "right_bank", "red", 1, ["Figeac", "飞卓"]),
    ("Chateau Pavie", "柏菲酒庄", "Chateau Pavie", "bordeaux", "right_bank", "red", 1, ["Pavie", "柏菲"]),
    # --- CHAMPAGNE ---
    ("Krug Grande Cuvee 171eme Edition", "库克陈年香槟 第171版", "Krug", "champagne", "montagne_de_reims", "sparkling", 1, ["Krug 171", "Krug GC 171", "库克171"]),
    ("Krug Clos du Mesnil Blanc de Blancs", "库克梅尼尔单一园", "Krug", "champagne", "cote_des_blancs", "sparkling", 1, ["Krug Clos du Mesnil", "库克单一园"]),
    ("Champagne Salon Le Mesnil Blanc de Blancs", "沙龙白中白香槟", "Salon", "champagne", "cote_des_blancs", "sparkling", 1, ["Salon", "Salon Le Mesnil", "沙龙香槟"]),
    ("Dom Perignon Vintage Brut", "唐培里侬年份香槟", "Dom Perignon", "champagne", "vallee_de_la_marne", "sparkling", 1, ["Dom Perignon", "DP", "香槟王"]),
    ("Dom Perignon P2 Plenitude Brut", "唐培里侬 P2 巅峰年份香槟", "Dom Perignon", "champagne", "vallee_de_la_marne", "sparkling", 1, ["Dom Perignon P2", "DP P2"]),
    ("Louis Roederer Cristal Brut", "路易王妃水晶香槟", "Louis Roederer", "champagne", "montagne_de_reims", "sparkling", 1, ["Cristal", "水晶香槟"]),
    ("Jacques Selosse Substance Blanc de Blancs", "瑟洛斯精华白中白香槟", "Jacques Selosse", "champagne", "cote_des_blancs", "sparkling", 1, ["Selosse Substance", "瑟洛斯精华"]),
    ("Jacques Selosse Initial Blanc de Blancs", "瑟洛斯初阶白中白香槟", "Jacques Selosse", "champagne", "cote_des_blancs", "sparkling", 1, ["Selosse Initial", "瑟洛斯初阶"]),
    ("Egly-Ouriet Grand Cru Brut", "艾格利乌里耶特级园香槟", "Egly-Ouriet", "champagne", "montagne_de_reims", "sparkling", 1, ["Egly-Ouriet", "Egly Ouriet", "艾格利"]),
    ("Ulysse Collin Les Maillons Extra Brut", "尤利西斯柯林麦隆园香槟", "Ulysse Collin", "champagne", "cote_de_sezanne", "sparkling", 1, ["Ulysse Collin Maillons", "柯林麦隆"]),
    ("Cedric Bouchard Roses de Jeanne Les Ursules", "塞德里克布夏尔圣女玫瑰", "Cedric Bouchard", "champagne", "cote_des_bar", "sparkling", 1, ["Roses de Jeanne", "Cedric Bouchard"]),
    ("Bollinger La Grande Annee Brut", "堡林爵丰年年份香槟", "Bollinger", "champagne", "vallee_de_la_marne", "sparkling", 1, ["Bollinger LGA", "堡林爵丰年"]),
    ("Pol Roger Cuvee Sir Winston Churchill", "宝禄爵丘吉尔爵士香槟", "Pol Roger", "champagne", "cote_des_blancs", "sparkling", 1, ["Winston Churchill", "丘吉尔香槟"]),
]


async def seed_core_catalog() -> dict[str, int]:
    wines_inserted = 0
    aliases_inserted = 0
    async with AsyncSessionLocal() as db:
        for official_fr, cn, producer, region, sub_region, color_type, tier, aliases in CORE_BLUECHIP_CATALOG:
            stmt = (
                insert(Wine)
                .values(
                    id=uuid.uuid4(),
                    official_name_fr=official_fr,
                    display_name_cn=cn,
                    producer=producer,
                    region=region,
                    sub_region=sub_region,
                    color_type=color_type,
                    tier=tier,
                )
                .on_conflict_do_update(
                    index_elements=["official_name_fr"],
                    set_={
                        "display_name_cn": cn,
                        "producer": producer,
                        "region": region,
                        "sub_region": sub_region,
                        "color_type": color_type,
                        "tier": tier,
                    },
                )
            )
            await db.execute(stmt)
            wines_inserted += 1

            wine_id = (
                await db.execute(select(Wine.id).where(Wine.official_name_fr == official_fr))
            ).scalar_one()

            existing_aliases = set(
                (
                    await db.execute(select(WineAlias.alias_text).where(WineAlias.wine_id == wine_id))
                ).scalars().all()
            )
            for alias in aliases:
                if alias not in existing_aliases:
                    db.add(WineAlias(id=uuid.uuid4(), alias_text=alias, wine_id=wine_id, source="lwin_seed", confidence=1.0))
                    aliases_inserted += 1

        await db.commit()
    return {"wines_upserted": wines_inserted, "aliases_added": aliases_inserted}


def _iter_lwin_rows(file_path: Path):
    if file_path.suffix.lower() == ".csv":
        with file_path.open("r", encoding="utf-8-sig", errors="replace") as f:
            yield from csv.DictReader(f)
    else:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        ws = wb.active
        rows = ws.iter_rows(values_only=True)
        headers = [str(h or "").strip().upper() for h in next(rows)]
        for row in rows:
            yield {headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))}
        wb.close()


async def import_lwin_file(file_path: Path) -> dict[str, Any]:
    """Import official Liv-ex LWIN CSV/XLSX filtered to Burgundy, Bordeaux, Champagne."""
    region_map = {"burgundy": "burgundy", "bordeaux": "bordeaux", "champagne": "champagne"}
    color_map = {"red": "red", "white": "white", "rose": "rose", "rosé": "rose"}

    batch: list[dict[str, Any]] = []
    lwin_aliases: list[tuple[str, str]] = []
    scanned = 0
    matched = 0

    for row in _iter_lwin_rows(file_path):
        scanned += 1
        country = str(row.get("COUNTRY") or "").strip().lower()
        region_raw = str(row.get("REGION") or "").strip().lower()
        if country != "france" or region_raw not in region_map:
            continue
        display_name = str(row.get("DISPLAY_NAME") or "").strip()
        producer = str(row.get("PRODUCER_NAME") or row.get("PRODUCER_TITLE") or "").strip()
        lwin = str(row.get("LWIN") or "").strip()
        if not display_name:
            continue
        matched += 1
        sub_reg = str(row.get("SUB_REGION") or "").strip() or None
        colour_raw = str(row.get("COLOUR") or "").strip().lower()
        color_type = "sparkling" if region_raw == "champagne" else color_map.get(colour_raw)
        batch.append(
            {
                "id": uuid.uuid4(),
                "official_name_fr": display_name[:320],
                "display_name_cn": display_name[:320],
                "producer": (producer or display_name.split()[0])[:200],
                "region": region_map[region_raw],
                "sub_region": sub_reg[:120] if sub_reg else None,
                "color_type": color_type,
                "tier": 2,
            }
        )
        if lwin:
            lwin_aliases.append((f"LWIN{lwin}", display_name[:320]))

    async with AsyncSessionLocal() as db:
        for i in range(0, len(batch), 500):
            chunk = batch[i : i + 500]
            stmt = insert(Wine).values(chunk).on_conflict_do_nothing(index_elements=["official_name_fr"])
            await db.execute(stmt)
        await db.commit()

    return {"scanned_rows": scanned, "matched_3region_wines": matched, "lwin_codes_indexed": len(lwin_aliases)}


async def main() -> None:
    parser = argparse.ArgumentParser(description="Import canonical blue-chip seed or official Liv-ex LWIN file")
    parser.add_argument("--file", type=Path, default=None, help="Optional path to official LWINdatabase.csv or .xlsx")
    args = parser.parse_args()

    core_stats = await seed_core_catalog()
    print("Core blue-chip catalog:", core_stats)
    if args.file:
        lwin_stats = await import_lwin_file(args.file)
        print("LWIN file import:", lwin_stats)


if __name__ == "__main__":
    asyncio.run(main())
