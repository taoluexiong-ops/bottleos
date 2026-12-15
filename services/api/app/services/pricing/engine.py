import asyncio
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from statistics import median
from typing import Literal
from uuid import UUID

from sqlalchemy import and_, select, update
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
from app.schemas.wine import ParsedWineItem, PriceQuoteOut, PricingBasis, PriceStatus, WinePricingResult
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
    (r"(?:CN¥|RMB)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "CNY"),
    (r"(?:JP¥)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "JPY"),
    (r"[¥￥]\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "YEN_AMBIGUOUS"),
    (r"\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", "USD"),
    (r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(EUR|USD|GBP|HKD|CHF|JPY|SGD|CNY)\b", "GROUP2"),
]

LOT_MULTIPLIER_RE = re.compile(
    r"(?:(\d{1,2})\s*[x×]\s*(?:750|375|1500)|case\s+of\s+(\d{1,2})|(\d{1,2})\s*bottles?\b|lot\s+of\s+(\d{1,2}))",
    re.IGNORECASE,
)

YEAR_4_RE = re.compile(r"\b(19[5-9]\d|20[0-2]\d)\b")
SIZE_EXPLICIT_RE = re.compile(
    r"\b(375|750|1500|3000|6000)\s*ml\b|\b(1\.5|3\.0?|6\.0?)\s*l\b|\b(magnum|jeroboam|double\s+magnum|half\s+bottle|demi)\b",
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


def _resolve_yen_currency(domain: str, default_currency: str, currency_hint: str | None = None) -> str:
    """Resolve ambiguous ¥/￥ using explicit hint, domain TLD, or caller default_currency (#05)."""
    if currency_hint and currency_hint.upper() in ("CNY", "JPY"):
        return currency_hint.upper()
    dom = (domain or "").lower()
    if dom.endswith(".jp") or ".co.jp" in dom or "enoteca" in dom or "firadis" in dom:
        return "JPY"
    if dom.endswith(".cn") or default_currency.upper() == "CNY":
        return "CNY"
    if default_currency.upper() == "JPY":
        return "JPY"
    return "CNY"


def _parse_price_hint(
    price_hint: str,
    currency_hint: str | None,
    domain: str,
    default_currency: str,
    lot_count: int,
) -> tuple[float, str, float | None, float | None] | None:
    """Parse single price or price range (e.g. '$350 - $450') without digit concatenation (#05)."""
    # Detect currency embedded in hint first
    detected_cur = currency_hint.upper() if currency_hint else None
    if not detected_cur:
        if "HK$" in price_hint or "HKD" in price_hint.upper():
            detected_cur = "HKD"
        elif "S$" in price_hint or "SGD" in price_hint.upper():
            detected_cur = "SGD"
        elif "CHF" in price_hint.upper():
            detected_cur = "CHF"
        elif "€" in price_hint or "EUR" in price_hint.upper():
            detected_cur = "EUR"
        elif "£" in price_hint or "GBP" in price_hint.upper():
            detected_cur = "GBP"
        elif "¥" in price_hint or "￥" in price_hint:
            detected_cur = _resolve_yen_currency(domain, default_currency, currency_hint)
        elif "$" in price_hint or "USD" in price_hint.upper():
            detected_cur = "USD"
        else:
            detected_cur = default_currency.upper()

    nums: list[float] = []
    for raw in re.findall(r"[0-9][0-9,]*(?:\.[0-9]{1,2})?", price_hint):
        try:
            v = float(raw.replace(",", ""))
            if v > 10:
                nums.append(v)
        except ValueError:
            continue
    if not nums:
        return None
    if len(nums) >= 2:
        low = round(min(nums[0], nums[1]) / lot_count, 2)
        high = round(max(nums[0], nums[1]) / lot_count, 2)
        mid = round((low + high) / 2.0, 2)
        return mid, detected_cur, low, high
    val = round(nums[0] / lot_count, 2)
    return val, detected_cur, None, None


def _detect_result_bottle_size(text: str) -> int | None:
    m = SIZE_EXPLICIT_RE.search(text)
    if not m:
        return None
    if m.group(1):
        return int(m.group(1))
    if m.group(2):
        liters = float(m.group(2))
        return int(round(liters * 1000))
    word = (m.group(3) or "").lower()
    if "half" in word or "demi" in word:
        return 375
    if "double" in word or "jeroboam" in word:
        return 3000
    if "magnum" in word:
        return 1500
    return None


def _result_matches_wine(sr: SearchResultItem, item: ParsedWineItem) -> bool:
    """
    Quote qualification guardrail (#02):
    - If target vintage is a 4-digit year and result explicitly mentions 4-digit years,
      require the target year to appear (reject Salon 2012 when looking up Salon 2013).
    - If result explicitly specifies a bottle size (e.g. 1500ml/Magnum) that conflicts
      with target 750ml baseline, reject it.
    """
    combined = f"{sr.title} {sr.snippet}"
    # 1. Vintage check
    if item.vintage.isdigit() and len(item.vintage) == 4:
        found_years = set(YEAR_4_RE.findall(combined))
        if found_years and item.vintage not in found_years:
            return False

    # 2. Bottle size check (external benchmark is unified on 750ml standard bottle)
    result_size = _detect_result_bottle_size(combined)
    if result_size is not None and result_size != 750:
        return False

    return True


def _extract_price_from_result(
    item: SearchResultItem,
    default_currency: str,
) -> tuple[float, str, str | None, float | None, float | None] | None:
    """
    Anti-hallucination deterministic price extractor from real SERP snippet/metadata.
    Returns (single_bottle_price, currency, lot_note, price_min, price_max) or None if noisy/unparseable.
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
        parsed_hint = _parse_price_hint(
            item.price_hint,
            item.currency_hint,
            item.source_domain,
            default_currency,
            lot_count,
        )
        if parsed_hint is not None:
            val, cur, pmin, pmax = parsed_hint
            return val, cur, lot_note, pmin, pmax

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
            if cur_tag == "GROUP2":
                currency = m.group(2).upper()
            elif cur_tag == "YEN_AMBIGUOUS":
                currency = _resolve_yen_currency(item.source_domain, default_currency, item.currency_hint)
            else:
                currency = cur_tag
            return round(val / lot_count, 2), currency, lot_note, None, None

    return None


def _filter_outliers(quotes: list[PriceQuoteOut]) -> list[PriceQuoteOut]:
    """PRD 6.2: Drop quotes deviating > 3x from median converted price."""
    if len(quotes) < 3:
        return quotes
    med = median(q.converted_price for q in quotes)
    if med <= 0:
        return quotes
    return [q for q in quotes if (med / 3.0) <= q.converted_price <= (med * 3.0)]


def _classify_pricing_basis(quotes: list[PriceQuoteOut]) -> PricingBasis:
    """Distinguish global benchmark vs local market vs uncorroborated single quote (#02)."""
    if not quotes:
        return "none"
    has_ws = any(q.source_type == "ws_ref" for q in quotes)
    distinct_sources = len({q.source_url for q in quotes})
    if has_ws or distinct_sources >= 3:
        return "global_benchmark"
    if distinct_sources >= 2:
        return "local_market"
    return "single_quote"


def _compute_verdict(
    menu_price: float | None,
    menu_currency: str | None,
    market_avg: float | None,
    display_currency: str,
    bottle_size_ml: int = 750,
    allow_verdict: bool = True,
) -> tuple[float | None, Literal["bargain", "fair", "high_markup", "unknown"], bool]:
    """
    Compute proportional 750ml markup multiple and verdict.
    Uses UNROUNDED raw multiple for < 0.8 anomaly threshold (#05) so 799/1000=0.799 triggers anomaly.
    """
    if menu_price is None or market_avg is None or market_avg <= 0:
        return None, "unknown", False
    converted_menu = convert_currency(menu_price, menu_currency or display_currency, display_currency)
    size_factor = max(1, bottle_size_ml) / 750.0
    menu_per_750 = converted_menu / size_factor
    raw_multiple = menu_per_750 / market_avg
    multiple = round(raw_multiple, 2)
    anomaly = raw_multiple < 0.8
    if not allow_verdict:
        return multiple, "unknown", anomaly
    if raw_multiple <= 1.6:
        return multiple, "bargain", anomaly
    if raw_multiple <= 2.6:
        return multiple, "fair", anomaly
    return multiple, "high_markup", anomaly


class WebSearchPriceProvider:
    """
    Decoupled PriceProvider (PRD 6.1):
    Combines WS public reference + 9-country compliant merchant whitelist + auction houses.
    Future WS Commercial API / Liv-ex / Wine Labs can implement the same interface without touching callers.
    """

    def __init__(self, search_provider: BaseSearchProvider | None = None) -> None:
        self._search = search_provider or get_search_provider()

    @property
    def is_mock(self) -> bool:
        return self._search.provider_name == "mock"

    async def fetch_live_quotes(
        self,
        item: ParsedWineItem,
        country_code: str,
        display_currency: str | None = None,
    ) -> tuple[list[PriceQuoteOut], PriceStatus | None, str | None]:
        """Returns (quotes, error_status, error_detail) with explicit unconfigured/error tracking (#04)."""
        cc = country_code.upper()
        target_currency = (display_currency or COUNTRY_CURRENCIES.get(cc, "CNY")).upper()
        vintage_part = "" if item.vintage.upper() == "NV" else item.vintage
        # External lookup is unified on 750ml standard bottle baseline
        base_q = f'"{item.official_name_fr}" {vintage_part}'.strip()

        ws_query = f"site:wine-searcher.com {base_q}"
        merchants = COUNTRY_MERCHANT_WHITELIST.get(cc, COUNTRY_MERCHANT_WHITELIST["HK"])[:5]
        merchant_site_clause = " OR ".join(f"site:{d}" for d in merchants)
        retail_query = f"({merchant_site_clause}) {base_q}"

        tasks: list[tuple[Literal["ws_ref", "local_retail", "auction"], asyncio.Future[list[SearchResultItem]]]] = [
            ("ws_ref", asyncio.ensure_future(self._search.search(ws_query, country_code=cc, num_results=4))),
            ("local_retail", asyncio.ensure_future(self._search.search(retail_query, country_code=cc, num_results=6))),
        ]

        if item.tier == 1 or (item.tier == 2 and item.vintage.isdigit() and int(item.vintage) <= 2016):
            auction_clause = " OR ".join(f"site:{d}" for d in AUCTION_HOUSE_DOMAINS[:4])
            auction_query = f"({auction_clause}) {base_q} auction"
            tasks.append(
                ("auction", asyncio.ensure_future(self._search.search(auction_query, country_code=cc, num_results=4)))
            )

        now_iso = datetime.now(UTC).isoformat()
        raw_quotes: list[PriceQuoteOut] = []
        errors: list[BaseException] = []

        results_list = await asyncio.gather(*(t[1] for t in tasks), return_exceptions=True)
        for (source_type, _), res in zip(tasks, results_list, strict=True):
            if isinstance(res, BaseException):
                errors.append(res)
                continue
            for sr in res:
                if not _result_matches_wine(sr, item):
                    continue
                default_cur = "USD" if source_type == "ws_ref" else (
                    "HKD" if cc == "CN" else COUNTRY_CURRENCIES.get(cc, "USD")
                )
                extracted = _extract_price_from_result(sr, default_cur)
                if not extracted:
                    continue
                price_amt, currency, lot_note, pmin, pmax = extracted
                converted = convert_currency(price_amt, currency, target_currency)
                effective_source_type: Literal["ws_ref", "local_retail", "auction"] = source_type
                if source_type == "ws_ref" and "wine-searcher.com" not in (sr.source_domain or "").lower():
                    effective_source_type = "local_retail"
                raw_quotes.append(
                    PriceQuoteOut(
                        source_type=effective_source_type,
                        source_name=sr.source_domain or source_type,
                        source_url=sr.url,
                        price_amount=price_amt,
                        price_min_amount=pmin,
                        price_max_amount=pmax,
                        currency=currency,
                        converted_price=converted,
                        display_currency=target_currency,
                        lot_note=lot_note,
                        checked_at=now_iso,
                    )
                )

        if not raw_quotes and len(errors) == len(tasks):
            first_err = str(errors[0])
            if "not configured" in first_err.lower():
                return [], "provider_unconfigured", first_err
            return [], "provider_error", first_err

        seen_urls: set[str] = set()
        deduped: list[PriceQuoteOut] = []
        for q in raw_quotes:
            if q.source_url not in seen_urls:
                seen_urls.add(q.source_url)
                deduped.append(q)

        return _filter_outliers(deduped), None, None


async def _load_cached_quotes(
    db: AsyncSession,
    wine_vintage_id: UUID,
    country_code: str,
    display_currency: str | None = None,
    *,
    is_mock: bool = False,
) -> tuple[list[PriceQuoteOut], bool, int | None]:
    """
    Return (quotes, is_stale, age_days) from active current wine_price_snapshots ONLY (#03, #04).
    Strictly isolates mock vs real cache and deduplicates to latest valid quote per source_url.
    """
    cc = country_code.upper()
    target_currency = (display_currency or COUNTRY_CURRENCIES.get(cc, "CNY")).upper()
    stmt = (
        select(WinePriceSnapshot)
        .where(
            and_(
                WinePriceSnapshot.wine_vintage_id == wine_vintage_id,
                WinePriceSnapshot.country_code == cc,
                WinePriceSnapshot.is_mock == is_mock,
                WinePriceSnapshot.is_current.is_(True),
            )
        )
        .order_by(WinePriceSnapshot.checked_at.desc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return [], False, None

    # Deduplicate by source_url keeping only the newest checked_at per URL (#03)
    latest_by_url: dict[str, WinePriceSnapshot] = {}
    for r in rows:
        if r.source_url not in latest_by_url:
            latest_by_url[r.source_url] = r
    active_rows = list(latest_by_url.values())

    now = datetime.now(UTC)
    oldest_checked = min(r.checked_at.astimezone(UTC) for r in active_rows)
    age_days = max(0, (now - oldest_checked).days)
    is_stale = any(
        (r.checked_at.astimezone(UTC) + timedelta(days=r.ttl_days)) < now for r in active_rows
    )

    quotes = [
        PriceQuoteOut(
            source_type=r.source_type,  # type: ignore[arg-type]
            source_name=r.source_name,
            source_url=r.source_url,
            price_amount=float(r.price_amount),
            price_min_amount=float(r.price_min_amount) if r.price_min_amount is not None else None,
            price_max_amount=float(r.price_max_amount) if r.price_max_amount is not None else None,
            currency=r.currency,
            converted_price=convert_currency(float(r.price_amount), r.currency, target_currency),
            display_currency=target_currency,
            lot_note=r.lot_note,
            checked_at=r.checked_at.astimezone(UTC).isoformat(),
        )
        for r in active_rows
    ]
    return quotes, is_stale, age_days


async def _persist_quotes(
    db: AsyncSession,
    wine_vintage_id: UUID,
    country_code: str,
    tier: int,
    quotes: list[PriceQuoteOut],
    *,
    is_mock: bool = False,
) -> None:
    """
    Archive prior current batch (is_current=False) and insert fresh active batch (#03, #04).
    Historical snapshots stay in DB for audit without polluting current market averages or staleness.
    """
    cc = country_code.upper()
    await db.execute(
        update(WinePriceSnapshot)
        .where(
            and_(
                WinePriceSnapshot.wine_vintage_id == wine_vintage_id,
                WinePriceSnapshot.country_code == cc,
                WinePriceSnapshot.is_mock == is_mock,
                WinePriceSnapshot.is_current.is_(True),
            )
        )
        .values(is_current=False)
    )
    now_ts = datetime.now(UTC)
    for q in quotes:
        ttl_days = 14 if q.source_type == "local_retail" else (30 if tier <= 2 else 120)
        usd_eq = convert_currency(q.price_amount, q.currency, "USD")
        db.add(
            WinePriceSnapshot(
                wine_vintage_id=wine_vintage_id,
                country_code=cc,
                source_type=q.source_type,
                price_amount=Decimal(str(q.price_amount)),
                price_min_amount=Decimal(str(q.price_min_amount)) if q.price_min_amount is not None else None,
                price_max_amount=Decimal(str(q.price_max_amount)) if q.price_max_amount is not None else None,
                currency=q.currency,
                usd_equivalent=Decimal(str(usd_eq)),
                source_name=q.source_name[:160],
                source_url=q.source_url,
                lot_note=q.lot_note[:160] if q.lot_note else None,
                is_mock=is_mock,
                is_current=True,
                checked_at=now_ts,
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
    search_provider = get_search_provider(search_provider_override)
    want_mock = search_provider.provider_name == "mock"

    quotes: list[PriceQuoteOut] = []
    cache_hit = False
    is_stale = False
    age_days: int | None = None
    error_status: PriceStatus | None = None
    error_detail: str | None = None

    if not force_refresh and item.wine_vintage_id is not None:
        quotes, is_stale, age_days = await _load_cached_quotes(
            db, item.wine_vintage_id, cc, target_currency, is_mock=want_mock
        )
        if quotes:
            cache_hit = True

    if not quotes or force_refresh:
        provider = WebSearchPriceProvider(search_provider)
        quotes, error_status, error_detail = await provider.fetch_live_quotes(item, cc, target_currency)
        cache_hit = False
        is_stale = False
        age_days = 0
        if quotes and item.wine_vintage_id is not None:
            await _persist_quotes(db, item.wine_vintage_id, cc, item.tier, quotes, is_mock=want_mock)

    if not quotes:
        return WinePricingResult(
            item_id=item.item_id,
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
            price_status=error_status or "no_public_price",
            pricing_basis="none",
            source_count=0,
            cache_hit=cache_hit,
            cache_age_days=age_days,
            error_detail=error_detail,
            quotes=[],
        )

    basis = _classify_pricing_basis(quotes)
    converted_prices = [q.converted_price for q in quotes]
    # Use median for >=3 retail/auction quotes without WS, or mean otherwise
    avg_price = round(
        median(converted_prices) if (len(converted_prices) >= 3 and not any(q.source_type == "ws_ref" for q in quotes))
        else (sum(converted_prices) / len(converted_prices)),
        2,
    )
    min_price = round(min(converted_prices), 2)
    max_price = round(max(converted_prices), 2)

    allow_verdict = basis in ("global_benchmark", "local_market")
    multiple, verdict, anomaly = _compute_verdict(
        item.menu_price,
        item.menu_currency,
        avg_price,
        target_currency,
        bottle_size_ml=item.bottle_size_ml,
        allow_verdict=allow_verdict,
    )
    status: PriceStatus = (
        "stale" if is_stale else ("insufficient_sources" if basis == "single_quote" else "ok")
    )

    return WinePricingResult(
        item_id=item.item_id,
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
        price_status=status,
        pricing_basis=basis,
        source_count=len(quotes),
        cache_hit=cache_hit,
        cache_age_days=age_days,
        anomaly_triggered=anomaly,
        quotes=quotes,
    )
