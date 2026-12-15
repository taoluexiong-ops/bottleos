import asyncio
import json
from collections.abc import AsyncGenerator
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.entitlements import (
    COUNTRY_TIMEZONES,
    SUPPORTED_DISPLAY_CURRENCIES,
    validate_free_search_input,
)
from app.db.models import Wine, WineVintage
from app.db.session import AsyncSessionLocal, get_db
from app.schemas.wine import (
    AnalyzeStreamRequest,
    ParsedWineItem,
    SingleWineSearchResponse,
    WinePricingResult,
)
from app.services.ingest.parser import parse_wine_input
from app.services.pricing.engine import price_single_wine
from app.services.pricing.fx import get_fx_snapshot, load_fx_rates_from_db
from app.services.sommelier.evaluator import evaluate_sommelier

router = APIRouter(prefix="/api/v1/wines", tags=["wines"])


@router.get("/fx-rates")
async def get_live_fx_rates(db: AsyncSession = Depends(get_db)) -> dict[str, object]:
    """Return current 8-currency FX rates (USD base) with provenance source and as_of_date."""
    await load_fx_rates_from_db(db)
    return get_fx_snapshot()


def _validate_currency(display_currency: str | None) -> str | None:
    if not display_currency:
        return None
    cur = display_currency.upper()
    if cur not in SUPPORTED_DISPLAY_CURRENCIES:
        raise HTTPException(status_code=400, detail=f"Unsupported display_currency: {cur}")
    return cur


def _sse_frame(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/analyze-stream")
async def analyze_wines_stream(
    req: AnalyzeStreamRequest,
    x_search_provider: str | None = Header(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> StreamingResponse:
    """
    Layer 2 & Layer 3 SSE pipeline (#01, #06, #12 fixed):
    - Preserves each input's unique item_id and original input index (zero swap across accents/duplicates).
    - Schedules Tier 1 -> Tier 2 -> Tier 3 waves with concurrency control.
    - Recomputes BOTH pricing AND sommelier on automatic double-check in preserved display_currency.
    - Isolates per-item exceptions into item_error events and guarantees sentinel termination in finally.
    """
    cc = req.country_code.upper()
    if cc not in COUNTRY_TIMEZONES:
        raise HTTPException(status_code=400, detail=f"Unsupported country_code: {cc}")
    target_currency = _validate_currency(req.display_currency)
    if user.tier == "free" and len(req.items) > 1:
        raise HTTPException(
            status_code=403,
            detail="批量酒单联网核查仅限内测（Beta）与 Pro 会员",
        )

    indexed_items: list[tuple[int, ParsedWineItem]] = list(enumerate(req.items))

    async def event_generator() -> AsyncGenerator[str, None]:
        yield _sse_frame(
            "session_started",
            {
                "scan_session_id": str(req.scan_session_id) if req.scan_session_id else None,
                "country_code": cc,
                "display_currency": target_currency,
                "total_items": len(indexed_items),
            },
        )

        sem = asyncio.Semaphore(4)
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def process_one(orig_idx: int, item: ParsedWineItem) -> None:
            try:
                async with sem, AsyncSessionLocal() as db:
                    pricing = await price_single_wine(
                        db,
                        item,
                        country_code=cc,
                        display_currency=target_currency,
                        force_refresh=False,
                        search_provider_override=x_search_provider,
                    )
                    await queue.put(
                        _sse_frame(
                            "item_priced",
                            {
                                "index": orig_idx,
                                "item_id": item.item_id,
                                "pricing": pricing.model_dump(mode="json"),
                            },
                        )
                    )

                    sommelier = await evaluate_sommelier(db, item, pricing)
                    await queue.put(
                        _sse_frame(
                            "item_sommelier",
                            {
                                "index": orig_idx,
                                "item_id": item.item_id,
                                "sommelier": sommelier.model_dump(mode="json"),
                            },
                        )
                    )

                    # Automatic Double Check on stale cache or < 0.8x anomaly (#06: refresh both pricing & sommelier)
                    if pricing.price_status == "stale" or pricing.anomaly_triggered:
                        refreshed = await price_single_wine(
                            db,
                            item,
                            country_code=cc,
                            display_currency=target_currency,
                            force_refresh=True,
                            search_provider_override=x_search_provider,
                        )
                        refreshed_sommelier = await evaluate_sommelier(db, item, refreshed)
                        refreshed.sommelier = refreshed_sommelier
                        await queue.put(
                            _sse_frame(
                                "item_double_checked",
                                {
                                    "index": orig_idx,
                                    "item_id": item.item_id,
                                    "reason": "anomaly_below_0_8x"
                                    if pricing.anomaly_triggered
                                    else "stale_cache_refresh",
                                    "pricing": refreshed.model_dump(mode="json"),
                                    "sommelier": refreshed_sommelier.model_dump(mode="json"),
                                },
                            )
                        )
            except Exception as exc:
                await queue.put(
                    _sse_frame(
                        "item_error",
                        {
                            "index": orig_idx,
                            "item_id": item.item_id,
                            "official_name_fr": item.official_name_fr,
                            "error": str(exc)[:300],
                        },
                    )
                )

        async def runner() -> None:
            try:
                # Wave-based execution: Tier 1 first so top estates appear immediately, preserving orig_idx & item_id
                for tier_wave in (1, 2, 3):
                    wave_pairs = [(i, it) for i, it in indexed_items if it.tier == tier_wave]
                    if wave_pairs:
                        await asyncio.gather(
                            *(process_one(i, it) for i, it in wave_pairs),
                            return_exceptions=True,
                        )
            finally:
                # #12: ALWAYS enqueue end-of-stream sentinel even if an unexpected exception occurs
                await queue.put(None)

        producer_task = asyncio.create_task(runner())
        try:
            while True:
                frame = await queue.get()
                if frame is None:
                    break
                yield frame
            yield _sse_frame("completed", {"total_processed": len(indexed_items)})
        finally:
            if not producer_task.done():
                producer_task.cancel()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{vintage_id}/double-check", response_model=WinePricingResult)
async def double_check_wine(
    vintage_id: UUID,
    country_code: str = Query(default="CN", min_length=2, max_length=2),
    display_currency: str | None = Query(default=None),
    menu_price: float | None = Query(default=None),
    menu_currency: str | None = Query(default=None),
    item_id: str | None = Query(default=None),
    x_search_provider: str | None = Header(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WinePricingResult:
    """
    Manual live Double Check that bypasses cache, refreshes wine_price_snapshots,
    preserves display_currency, and recomputes sommelier evaluation together (#06).
    """
    cc = country_code.upper()
    if cc not in COUNTRY_TIMEZONES:
        raise HTTPException(status_code=400, detail=f"Unsupported country_code: {cc}")
    target_currency = _validate_currency(display_currency)

    vintage_row = (
        await db.execute(select(WineVintage).where(WineVintage.id == vintage_id))
    ).scalar_one_or_none()
    if vintage_row is None:
        raise HTTPException(status_code=404, detail="Wine vintage not found")

    wine_row = (
        await db.execute(select(Wine).where(Wine.id == vintage_row.wine_id))
    ).scalar_one_or_none()
    if wine_row is None:
        raise HTTPException(status_code=404, detail="Wine entity not found")

    item = ParsedWineItem(
        item_id=item_id or str(vintage_row.id),
        raw_text=f"{wine_row.official_name_fr} {vintage_row.vintage}",
        official_name_fr=wine_row.official_name_fr,
        display_name_cn=wine_row.display_name_cn or wine_row.official_name_fr,
        producer=wine_row.producer,
        region=wine_row.region if wine_row.region in ("burgundy", "bordeaux", "champagne") else "other",  # type: ignore[arg-type]
        sub_region=wine_row.sub_region,
        color_type=wine_row.color_type,
        vintage=vintage_row.vintage,
        bottle_size_ml=vintage_row.bottle_size_ml,
        champagne_edition=vintage_row.champagne_edition or None,
        tier=wine_row.tier,
        menu_price=menu_price,
        menu_currency=menu_currency,
        wine_vintage_id=vintage_row.id,
    )
    pricing = await price_single_wine(
        db,
        item,
        country_code=cc,
        display_currency=target_currency,
        force_refresh=True,
        search_provider_override=x_search_provider,
    )
    pricing.sommelier = await evaluate_sommelier(db, item, pricing)
    return pricing


@router.get("/search", response_model=SingleWineSearchResponse)
async def search_single_wine(
    q: str = Query(..., min_length=1),
    country_code: str = Query(default="CN", min_length=2, max_length=2),
    display_currency: str | None = Query(default=None),
    x_llm_provider: str | None = Header(default=None),
    x_search_provider: str | None = Header(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SingleWineSearchResponse:
    """Single-wine search (cache-first, live fallback + unified auto double-check). Free tier capped."""
    cc = country_code.upper()
    if cc not in COUNTRY_TIMEZONES:
        raise HTTPException(status_code=400, detail=f"Unsupported country_code: {cc}")
    target_currency = _validate_currency(display_currency)

    if user.tier == "free":
        check = validate_free_search_input(q)
        if not check.valid:
            raise HTTPException(status_code=403, detail=check.reason)

    items, _, _ = await parse_wine_input(
        db,
        raw_text=q.strip(),
        country_code=cc,
        llm_provider_override=x_llm_provider,
    )
    if not items:
        raise HTTPException(status_code=404, detail="未能识别出有效酒款名称")

    target = items[0]
    pricing = await price_single_wine(
        db,
        target,
        country_code=cc,
        display_currency=target_currency,
        force_refresh=False,
        search_provider_override=x_search_provider,
    )
    # Unified auto double-check standard with batch analyze-stream (#06)
    if pricing.price_status == "stale" or pricing.anomaly_triggered:
        pricing = await price_single_wine(
            db,
            target,
            country_code=cc,
            display_currency=target_currency,
            force_refresh=True,
            search_provider_override=x_search_provider,
        )

    sommelier = await evaluate_sommelier(db, target, pricing)
    pricing.sommelier = sommelier

    return SingleWineSearchResponse(
        query=q.strip(),
        country_code=cc,
        parsed=target,
        pricing=pricing,
        sommelier=sommelier,
    )
