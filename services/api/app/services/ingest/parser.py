import re
import time
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entitlements import COUNTRY_CURRENCIES
from app.db.models import AIEvalAndTrainingLog, Wine, WineAlias, WineVintage
from app.gateway.llm_router import LLMGateway
from app.schemas.wine import ParsedWineItem, ParsedWineListLLM, TierBreakdown

LAYER1_SYSTEM_PROMPT = """You are BottleOS Layer 1 Wine Normalization Engine, an elite Master Sommelier specializing ONLY in Burgundy, Bordeaux, and Champagne.

For every wine entry found in the user's menu, text, spreadsheet, or image, extract and normalize into strict JSON:
1. official_name_fr: Canonical French official name (expand abbreviations, e.g., 'Leflaive Puligny Pucelles' -> 'Domaine Leflaive Puligny-Montrachet 1er Cru Les Pucelles', 'DRC RSV' -> 'Domaine de la Romanee-Conti Romanee-Saint-Vivant Grand Cru', 'Krug 171' -> 'Krug Grande Cuvee 171eme Edition').
2. display_name_cn: Standard fine-wine Chinese name.
3. producer: Canonical producer/domaine/maison name.
4. region: 'burgundy', 'bordeaux', 'champagne', or 'other' (if outside the 3 core French regions).
5. vintage: 4-digit year string (e.g., '2019') or 'NV'.
6. bottle_size_ml: Detect and preserve explicit bottle size printed on the menu (375, 750, 1500, 3000, 6000); default to 750 when unspecified. Never infer bottle size from a price number (e.g., '¥1500' is a price, not 1500ml). External market lookup remains unified on the 750ml standard bottle baseline; downstream pricing uses bottle_size_ml for proportional 750ml comparison and clear non-standard bottle labeling.
7. is_second_wine: STRICTLY distinguish Bordeaux Grand Vin vs Second Wine (e.g., Carruades de Lafite, Pavillon Rouge, Les Forts de Latour, Petit Mouton -> true; Chateau Lafite Rothschild -> false).
8. Champagne attributes: Identify champagne_edition (e.g., '171eme Edition'), disgorgement_info, dosage_style (Brut Nature / Extra Brut / BdB / Rose).
9. tier:
   - 1: Blue-chip & cult estates (Bordeaux First Growths / Super Seconds / Petrus / Le Pin; Burgundy top domaines like DRC, Leroy, Rousseau, Roumier, Leflaive, Coche-Dury, Raveneau, Mugnier; Champagne Krug, Salon, Dom Perignon, Cristal, Selosse, Ulysse Collin, Cedric Bouchard).
   - 2: Notable fine estates, Burgundy Premier Cru stars, Classified Bordeaux, respected Grower Champagnes.
   - 3: Regional/entry-level or obscure producers.
10. menu_price & menu_currency: Extract the numeric menu price ONLY when clearly aligned with this wine entry. If the price is missing, illegible, blurred, or ambiguously misaligned across columns/rows, MUST return menu_price=null (NEVER guess or force-align a price from a neighboring line—the downstream pricing engine will fall back to displaying the 750ml WS/market reference average for user verification).
11. confidence: 0.0-1.0. If < 0.75, set needs_review=true and supply 2-3 candidate_matches.
"""

# Built-in abbreviation/mock normalizer for deterministic offline testing & fast alias resolution
KNOWN_SHORTHANDS: list[tuple[str, dict[str, object]]] = [
    (
        "krug 171",
        {
            "official_name_fr": "Krug Grande Cuvee 171eme Edition",
            "display_name_cn": "库克陈年香槟 第171版",
            "producer": "Krug",
            "region": "champagne",
            "vintage": "NV",
            "champagne_edition": "171eme Edition",
            "tier": 1,
        },
    ),
    (
        "drc rsv",
        {
            "official_name_fr": "Domaine de la Romanee-Conti Romanee-Saint-Vivant Grand Cru",
            "display_name_cn": "罗曼尼康帝 圣维旺特级园",
            "producer": "Domaine de la Romanee-Conti",
            "region": "burgundy",
            "tier": 1,
        },
    ),
    (
        "leflaive puligny pucelles",
        {
            "official_name_fr": "Domaine Leflaive Puligny-Montrachet 1er Cru Les Pucelles",
            "display_name_cn": "勒弗莱 普里尼蒙哈榭 少女一级园",
            "producer": "Domaine Leflaive",
            "region": "burgundy",
            "tier": 1,
        },
    ),
    (
        "carruades de lafite",
        {
            "official_name_fr": "Carruades de Lafite",
            "display_name_cn": "小拉菲（拉菲珍宝）",
            "producer": "Chateau Lafite Rothschild",
            "region": "bordeaux",
            "is_second_wine": True,
            "tier": 2,
        },
    ),
    (
        "拉菲",
        {
            "official_name_fr": "Chateau Lafite Rothschild",
            "display_name_cn": "拉菲古堡（正牌）",
            "producer": "Chateau Lafite Rothschild",
            "region": "bordeaux",
            "is_second_wine": False,
            "tier": 1,
        },
    ),
    (
        "salon",
        {
            "official_name_fr": "Champagne Salon Le Mesnil Blanc de Blancs",
            "display_name_cn": "沙龙白中白香槟",
            "producer": "Salon",
            "region": "champagne",
            "dosage_style": "Blanc de Blancs",
            "tier": 1,
        },
    ),
]

YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-2]\d)\b")
PRICE_RE = re.compile(r"(?:¥|￥|HK\$|US\$|\$|€|£|CHF|SGD|S\$)?\s*([0-9]{2,6}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)")


def _detect_bottle_size(line: str) -> int:
    lower = line.lower()
    if "375" in lower or "half" in lower or "demi" in lower or "半瓶" in lower:
        return 375
    if "1500" in lower or "1.5l" in lower or "magnum" in lower or "大瓶" in lower:
        return 1500
    if "3000" in lower or "3l" in lower or "jeroboam" in lower:
        return 3000
    return 750


def _heuristic_parse_lines(raw_text: str, default_currency: str) -> list[ParsedWineItem]:
    """Deterministic fallback parser used in 'mock' provider mode or offline unit tests."""
    items: list[ParsedWineItem] = []
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("---"):
            continue

        lower = line.lower()
        year_match = YEAR_RE.search(line)
        vintage = year_match.group(1) if year_match else "NV"
        bottle_size = _detect_bottle_size(line)

        # Extract trailing menu price (exclude year match)
        line_without_year = YEAR_RE.sub("", line, count=1) if year_match else line
        line_without_size = re.sub(r"\b(375|750|1500|3000)\s*ml\b", "", line_without_year, flags=re.IGNORECASE)
        price_matches = list(PRICE_RE.finditer(line_without_size))
        menu_price: float | None = None
        if price_matches:
            raw_num = price_matches[-1].group(1).replace(",", "")
            try:
                val = float(raw_num)
                if val >= 20:
                    menu_price = val
            except ValueError:
                pass

        matched_meta: dict[str, object] | None = None
        for key, meta in KNOWN_SHORTHANDS:
            if key in lower:
                matched_meta = meta
                break

        if matched_meta:
            items.append(
                ParsedWineItem(
                    raw_text=line,
                    official_name_fr=str(matched_meta["official_name_fr"]),
                    display_name_cn=str(matched_meta.get("display_name_cn", "")),
                    producer=str(matched_meta.get("producer", "")),
                    region=matched_meta.get("region", "burgundy"),  # type: ignore[arg-type]
                    vintage=str(matched_meta.get("vintage", vintage)),
                    bottle_size_ml=bottle_size,
                    is_second_wine=bool(matched_meta.get("is_second_wine", False)),
                    champagne_edition=(
                        str(matched_meta["champagne_edition"])
                        if matched_meta.get("champagne_edition")
                        else None
                    ),
                    dosage_style=(
                        str(matched_meta["dosage_style"]) if matched_meta.get("dosage_style") else None
                    ),
                    tier=int(matched_meta.get("tier", 2)),
                    menu_price=menu_price,
                    menu_currency=default_currency if menu_price is not None else None,
                    confidence=0.95,
                    needs_review=False,
                )
            )
        else:
            region = "champagne" if ("champagne" in lower or "香槟" in lower or "brut" in lower) else (
                "bordeaux" if ("chateau" in lower or "château" in lower or "波尔多" in lower or "pauillac" in lower or "margaux" in lower) else "burgundy"
            )
            cleaned_name = re.sub(r"\s*\|.*$", "", line).strip()
            cleaned_name = YEAR_RE.sub("", cleaned_name).strip(" -|¥$€£0123456789,.")
            if not cleaned_name:
                cleaned_name = line
            items.append(
                ParsedWineItem(
                    raw_text=line,
                    official_name_fr=cleaned_name,
                    display_name_cn=cleaned_name,
                    producer=cleaned_name.split()[0] if cleaned_name.split() else "Unknown",
                    region=region,  # type: ignore[arg-type]
                    vintage=vintage,
                    bottle_size_ml=bottle_size,
                    tier=2,
                    menu_price=menu_price,
                    menu_currency=default_currency if menu_price is not None else None,
                    confidence=0.82,
                    needs_review=False,
                )
            )
    return items


async def upsert_parsed_wines(
    db: AsyncSession,
    items: list[ParsedWineItem],
) -> list[ParsedWineItem]:
    """Ensure each parsed wine & vintage exists in PostgreSQL and attach wine_vintage_id."""
    enriched: list[ParsedWineItem] = []
    for item in items:
        if item.confidence < 0.75:
            item.needs_review = True

        # 1. Check alias table or canonical wines table
        wine = (
            await db.execute(select(Wine).where(Wine.official_name_fr == item.official_name_fr))
        ).scalar_one_or_none()

        if wine is None:
            alias_row = (
                await db.execute(
                    select(WineAlias).where(WineAlias.alias_text.ilike(item.raw_text[:300]))
                )
            ).scalar_one_or_none()
            if alias_row is not None:
                wine = (
                    await db.execute(select(Wine).where(Wine.id == alias_row.wine_id))
                ).scalar_one_or_none()

        if wine is None:
            wine = Wine(
                id=uuid.uuid4(),
                official_name_fr=item.official_name_fr[:320],
                display_name_cn=(item.display_name_cn or item.official_name_fr)[:320],
                producer=(item.producer or "Unknown")[:200],
                region=item.region if item.region in ("burgundy", "bordeaux", "champagne") else "other",
                sub_region=item.sub_region,
                tier=item.tier,
            )
            db.add(wine)
            await db.flush()

        edition_key = item.champagne_edition or ""
        vintage_row = (
            await db.execute(
                select(WineVintage).where(
                    WineVintage.wine_id == wine.id,
                    WineVintage.vintage == item.vintage,
                    WineVintage.bottle_size_ml == item.bottle_size_ml,
                    WineVintage.champagne_edition == edition_key,
                )
            )
        ).scalar_one_or_none()

        if vintage_row is None:
            vintage_row = WineVintage(
                id=uuid.uuid4(),
                wine_id=wine.id,
                vintage=item.vintage[:16],
                bottle_size_ml=item.bottle_size_ml,
                champagne_edition=edition_key[:64],
                disgorgement_info=item.disgorgement_info,
            )
            db.add(vintage_row)
            await db.flush()

        item.wine_vintage_id = vintage_row.id
        enriched.append(item)

    await db.commit()
    return enriched


def compute_tier_breakdown(items: list[ParsedWineItem]) -> TierBreakdown:
    t1 = sum(1 for i in items if i.region != "other" and i.tier == 1)
    t2 = sum(1 for i in items if i.region != "other" and i.tier == 2)
    t3 = sum(1 for i in items if i.region != "other" and i.tier == 3)
    oos = sum(1 for i in items if i.region == "other")
    return TierBreakdown(
        tier1_count=t1,
        tier2_count=t2,
        tier3_count=t3,
        out_of_scope_count=oos,
    )


async def parse_wine_input(
    db: AsyncSession,
    *,
    raw_text: str = "",
    image_bytes: bytes | None = None,
    image_mime_type: str = "image/jpeg",
    country_code: str = "CN",
    llm_provider_override: str | None = None,
) -> tuple[list[ParsedWineItem], str, int]:
    """Run Layer 1 wine normalization through LLMGateway (with offline mock support)."""
    default_currency = COUNTRY_CURRENCIES.get(country_code.upper(), "CNY")
    gateway = LLMGateway()
    provider = gateway.get_provider(llm_provider_override)
    start = time.perf_counter()

    if provider.provider_name == "mock":
        items = _heuristic_parse_lines(raw_text, default_currency)
        latency_ms = max(1, int((time.perf_counter() - start) * 1000))
        model_used = "mock-flash"
    else:
        tier = "pro" if image_bytes is not None else "flash"
        user_prompt = (
            f"Target country: {country_code.upper()} (default currency: {default_currency}).\n"
            f"Extract and normalize all wines from the following input:\n\n{raw_text or '[See attached wine list image]'}"
        )
        parsed_result, meta = await provider.generate_json(
            system_prompt=LAYER1_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_schema=ParsedWineListLLM,
            tier=tier,  # type: ignore[arg-type]
            image_bytes=image_bytes,
            image_mime_type=image_mime_type,
        )
        items = parsed_result.items
        latency_ms = meta.latency_ms
        model_used = f"{meta.provider}:{meta.model}"

    enriched = await upsert_parsed_wines(db, items)

    # Record anonymized evaluation & Stage 3 fine-tuning log
    db.add(
        AIEvalAndTrainingLog(
            task_type="parse",
            provider=provider.provider_name,
            model_name=model_used,
            input_payload_json={"text_preview": raw_text[:1000], "has_image": image_bytes is not None},
            output_payload_json={"items": [i.model_dump(mode="json") for i in enriched]},
            latency_ms=latency_ms,
        )
    )
    await db.commit()
    return enriched, model_used, latency_ms
