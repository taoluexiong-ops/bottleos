import asyncio
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from statistics import median
from typing import Literal
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entitlements import COUNTRY_CURRENCIES
from app.db.models import WinePriceSnapshot
from app.providers.search import (
    AUCTION_HOUSE_DOMAINS,
    COUNTRY_MERCHANT_WHITELIST,
    BaseSearchProvider,
    SearchResultItem,
    get_search_provider,
)
from app.schemas.wine import ParsedWineItem, PriceQuoteOut, WinePricingResult
from app.services.pricing.fx import convert_currency

# Noise keywords to reject (empty bottles, accessories, En Primeur / futures)
NOISE_KEYWORDS = (
    "empty bottle",
    "空瓶",
    "poster",
    "glassware",
    "decanter",
    "en primeur",
    "pre-arrival",
    "pre arrival",
    "futures",
    "期酒",
)

CURRENCY_PATTERNS: list[tuple[str, str]] = [
    (r"HK\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "HKD"),
    (r"S\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "SGD"),
    (r"US\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "USD"),
    (r"CHF\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "CHF"),
    (r"€\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "EUR"),
    (r"£\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "GBP"),
    (r"¥\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "JPY"),
    (r"\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "USD"),
    (r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(EUR|USD|GBP|HKD|CHF|JPY|SGD|CNY)\b", "GROUP2"),
]

LOT_MULTIPLIER_RE = re.compile(
    r"(?:(\d{1,2})\s*[x×]\s*(?:750|375|1500)|case\s+of\s+(\d{1,2})|(\d{1,2})\s*bottles?\b|lot\s+of\s+(\d{1,2}))",
    re.IGNORECASE,
)


def _extract_lot_count(text: str) -> int:
    match = LOT_MULTIPLIER_RE.search(text)
    if not match:
        return 1
    for grp in match.groups():
        if grp and grp.isdigit():
            n = int(grp)
            if 2 <= n <= 24:
                return n
    return 1


def _extract_price_from_result(
    item: SearchResultItem,
    default_currency: str,
) -> tuple[float, str, str | None] | None:
    """
    Anti-hallucination deterministic price extractor from real SERP snippet/metadata.
    Returns (single_bottle_price, currency, lot_note) or None if noisy/unparseable.
    """
    combined = f"{item.title} {item.snippet}"
    lower = combined.lower()
    if any(noise in lower for noise in NOISE_KEYWORDS):
        return None
    if not item.url or not item.url.startswith("http"):
        return None

    lot_count = _extract_lot_count(combined)
    lot_note = f"拆自 {lot_count} 瓶整箱/拍品" if lot_count > 1 else None

    if item.price_hint:
        cleaned_hint = re.sub(r"[^0-9.]", "", item.price_hint)
        if cleaned_hint:
            try:
                val = float(cleaned_hint)
                if val > 10:
                    cur = (item.currency_hint or default_currency).upper()
                    return round(val / lot_count, 2), cur, lot_note
            except ValueError:
                pass

    for pattern, cur_tag in CURRENCY_PATTERNS:
        m = re.search(pattern, combined, re.IGNORECASE)
        if m:
            raw_num = m.group(1).replace(",", "")
            try:
                val = float(raw_num)
            except ValueError:
                continue
            if val < 15:
                continue
            currency = m.group(2).upper() if cur_tag == "GROUP2" else cur_tag
            return round(val / lot_count, 2), currency, lot_note

    return None


def _filter_outliers(quotes: list[PriceQuoteOut]) -> list[PriceQuoteOut]:
    """PRD 6.2: Drop quotes deviating > 3x from median converted price."""
    if len(quotes) < 3:
        return quotes
    med = median(q.converted_price for q in quotes)
    if med <= 0:
        return quotes
    return [q for q in quotes if (med / 3.0) <= q.converted_price <= (med * 3.0)]


def _compute_verdict(
    menu_price: float | None,
    menu_currency: str | None,
    market_avg: float | None,
    display_currency: str,
) -> tuple[float | None, Literal["bargain", "fair", "high_markup", "unknown"], bool]:
    if menu_price is None or market_avg is None or market_avg <= 0:
        return None, "unknown", False
    converted_menu = convert_currency(menu_price, menu_currency or display_currency, display_currency)
    multiple = round(converted_menu / market_avg, 2)
    anomaly = multiple < 0.8
    if multiple <= 1.6:
        return multiple, "bargain", anomaly
    if multiple <= 2.6:
        return multiple, "fair", anomaly
    return multiple, "high_markup", anomaly


class WebSearchPriceProvider:
    """
    Decoupled PriceProvider (PRD 6.1):
    Combines WS public reference + 9-country compliant merchant whitelist + auction houses.
    Future WS Commercial API / Liv-ex can implement the same interface without touching callers.
    """

    def __init__(self, search_provider: BaseSearchProvider | None = None) -> None:
        self._search = search_provider or get_search_provider()

    async def fetch_live_quotes(
        self,
        item: ParsedWineItem,
        country_code: str,
        display_currency: str | None = None,
    ) -> list[PriceQuoteOut]:
        cc = country_code.upper()
        target_currency = (display_currency or COUNTRY_CURRENCIES.get(cc, "CNY")).upper()
        vintage_part = "" if item.vintage.upper() == "NV" else item.vintage
        size_part = "" if item.bottle_size_ml == 750 else f"{item.bottle_size_ml}ml"
        base_q = f'"{item.official_name_fr}" {vintage_part} {size_part}'.strip()

        # 1. WS reference query
        ws_query = f"site:wine-searcher.com {base_q}"

        # 2. Country-specific vertical merchant whitelist query (CN anchors on HK duty-free)
        merchants = COUNTRY_MERCHANT_WHITELIST.get(cc, COUNTRY_MERCHANT_WHITELIST["HK"])[:5]
        merchant_site_clause = " OR ".join(f"site:{d}" for d in merchants)
        retail_query = f"({merchant_site_clause}) {base_q}"

        tasks: list[tuple[Literal["ws_ref", "local_retail", "auction"], asyncio.Future[list[SearchResultItem]]]] = [
            ("ws_ref", asyncio.ensure_future(self._search.search(ws_query, country_code=cc, num_results=4))),
            ("local_retail", asyncio.ensure_future(self._search.search(retail_query, country_code=cc, num_results=6))),
        ]

        # 3. Auction house query for Tier 1 (and high-end vintage Tier 2)
        if item.tier == 1 or (item.tier == 2 and item.vintage.isdigit() and int(item.vintage) <= 2016):
            auction_clause = " OR ".join(f"site:{d}" for d in AUCTION_HOUSE_DOMAINS[:4])
            auction_query = f"({auction_clause}) {base_q} auction"
            tasks.append(
                ("auction", asyncio.ensure_future(self._search.search(auction_query, country_code=cc, num_results=4)))
            )

        now_iso = datetime.now(UTC).isoformat()
        raw_quotes: list[PriceQuoteOut] = []

        results_list = await asyncio.gather(*(t[1] for t in tasks), return_exceptions=True)
        for (source_type, _), res in zip(tasks, results_list, strict=True):
            if isinstance(res, BaseException):
                continue
            for sr in res:
                default_cur = "USD" if source_type == "ws_ref" else (
                    "HKD" if cc == "CN" else COUNTRY_CURRENCIES.get(cc, "USD")
                )
                extracted = _extract_price_from_result(sr, default_cur)
                if not extracted:
                    continue
                price_amt, currency, lot_note = extracted
                converted = convert_currency(price_amt, currency, target_currency)
                raw_quotes.append(
                    PriceQuoteOut(
                        source_type=source_type,
                        source_name=sr.source_domain or source_type,
                        source_url=sr.url,
                        price_amount=price_amt,
                        currency=currency,
                        converted_price=converted,
                        display_currency=target_currency,
                        lot_note=lot_note,
                        checked_at=now_iso,
                    )
                )

        # Deduplicate by source_url and filter extreme outliers
        seen_urls: set[str] = set()
        deduped: list[PriceQuoteOut] = []
        for q in raw_quotes:
            if q.source_url not in seen_urls:
                seen_urls.add(q.source_url)
                deduped.append(q)

        return _filter_outliers(deduped)


async def _load_cached_quotes(
    db: AsyncSession,
    wine_vintage_id: UUID,
    country_code: str,
    display_currency: str | None = None,
) -> tuple[list[PriceQuoteOut], bool, int | None]:
    """Return (quotes, is_stale, age_days) from wine_price_snapshots."""
    cc = country_code.upper()
    target_currency = (display_currency or COUNTRY_CURRENCIES.get(cc, "CNY")).upper()
    stmt = (
        select(WinePriceSnapshot)
        .where(
            and_(
                WinePriceSnapshot.wine_vintage_id == wine_vintage_id,
                WinePriceSnapshot.country_code == cc,
            )
        )
        .order_by(WinePriceSnapshot.checked_at.desc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return [], False, None

    now = datetime.now(UTC)
    oldest_checked = min(r.checked_at.astimezone(UTC) for r in rows)
    age_days = max(0, (now - oldest_checked).days)
    is_stale = any(
        (r.checked_at.astimezone(UTC) + timedelta(days=r.ttl_days)) < now for r in rows
    )

    quotes = [
        PriceQuoteOut(
            source_type=r.source_type,  # type: ignore[arg-type]
            source_name=r.source_name,
            source_url=r.source_url,
            price_amount=float(r.price_amount),
            currency=r.currency,
            converted_price=convert_currency(float(r.price_amount), r.currency, target_currency),
            display_currency=target_currency,
            checked_at=r.checked_at.astimezone(UTC).isoformat(),
        )
        for r in rows
    ]
    return quotes, is_stale, age_days


async def _persist_quotes(
    db: AsyncSession,
    wine_vintage_id: UUID,
    country_code: str,
    tier: int,
    quotes: list[PriceQuoteOut],
) -> None:
    cc = country_code.upper()
    for q in quotes:
        ttl_days = 14 if q.source_type == "local_retail" else (30 if tier <= 2 else 120)
        usd_eq = convert_currency(q.price_amount, q.currency, "USD")
        db.add(
            WinePriceSnapshot(
                wine_vintage_id=wine_vintage_id,
                country_code=cc,
                source_type=q.source_type,
                price_amount=Decimal(str(q.price_amount)),
                currency=q.currency,
                usd_equivalent=Decimal(str(usd_eq)),
                source_name=q.source_name[:160],
                source_url=q.source_url,
                ttl_days=ttl_days,
            )
        )
    await db.commit()


async def price_single_wine(
    db: AsyncSession,
    item: ParsedWineItem,
    *,
    country_code: str = "CN",
    display_currency: str | None = None,
    force_refresh: bool = False,
    search_provider_override: str | None = None,
) -> WinePricingResult:
    cc = country_code.upper()
    target_currency = (display_currency or COUNTRY_CURRENCIES.get(cc, "CNY")).upper()

    quotes: list[PriceQuoteOut] = []
    cache_hit = False
    is_stale = False
    age_days: int | None = None

    if not force_refresh and item.wine_vintage_id is not None:
        quotes, is_stale, age_days = await _load_cached_quotes(
            db, item.wine_vintage_id, cc, target_currency
        )
        if quotes:
            cache_hit = True

    if not quotes or force_refresh:
        provider = WebSearchPriceProvider(get_search_provider(search_provider_override))
        quotes = await provider.fetch_live_quotes(item, cc, target_currency)
        cache_hit = False
        is_stale = False
        age_days = 0
        if quotes and item.wine_vintage_id is not None:
            await _persist_quotes(db, item.wine_vintage_id, cc, item.tier, quotes)

    if not quotes:
        return WinePricingResult(
            wine_vintage_id=item.wine_vintage_id,
            official_name_fr=item.official_name_fr,
            display_name_cn=item.display_name_cn or item.official_name_fr,
            region=item.region,
            vintage=item.vintage,
            bottle_size_ml=item.bottle_size_ml,
            tier=item.tier,
            menu_price=item.menu_price,
            menu_currency=item.menu_currency,
            display_currency=target_currency,
            price_status="no_public_price",
            cache_hit=cache_hit,
            cache_age_days=age_days,
            quotes=[],
        )

    converted_prices = [q.converted_price for q in quotes]
    avg_price = round(sum(converted_prices) / len(converted_prices), 2)
    min_price = round(min(converted_prices), 2)
    max_price = round(max(converted_prices), 2)

    multiple, verdict, anomaly = _compute_verdict(
        item.menu_price, item.menu_currency, avg_price, target_currency
    )

    return WinePricingResult(
        wine_vintage_id=item.wine_vintage_id,
        official_name_fr=item.official_name_fr,
        display_name_cn=item.display_name_cn or item.official_name_fr,
        region=item.region,
        vintage=item.vintage,
        bottle_size_ml=item.bottle_size_ml,
        tier=item.tier,
        menu_price=item.menu_price,
        menu_currency=item.menu_currency,
        display_currency=target_currency,
        market_avg_price=avg_price,
        market_min_price=min_price,
        market_max_price=max_price,
        markup_multiple=multiple,
        value_verdict=verdict,
        price_status="stale" if is_stale else "ok",
        cache_hit=cache_hit,
        cache_age_days=age_days,
        anomaly_triggered=anomaly,
        quotes=quotes,
    )
