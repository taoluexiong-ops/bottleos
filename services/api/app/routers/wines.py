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
from app.services.sommelier.evaluator import evaluate_sommelier

router = APIRouter(prefix="/api/v1/wines", tags=["wines"])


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
    Layer 2 & Layer 3 SSE pipeline:
    Schedules Tier 1 -> Tier 2 -> Tier 3 with concurrency control,
    streaming item_priced, item_sommelier, and automatic item_double_checked events.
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

    # Sort items by Tier priority (Tier 1 first, then Tier 2, then Tier 3)
    ordered_items = sorted(req.items, key=lambda x: (x.tier, x.official_name_fr))

    async def event_generator() -> AsyncGenerator[str, None]:
        yield _sse_frame(
            "session_started",
            {
                "scan_session_id": str(req.scan_session_id) if req.scan_session_id else None,
                "country_code": cc,
                "display_currency": target_currency,
                "total_items": len(ordered_items),
            },
        )

        sem = asyncio.Semaphore(4)
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def process_one(idx: int, item: ParsedWineItem) -> None:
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
                        {"index": idx, "pricing": pricing.model_dump(mode="json")},
                    )
                )

                sommelier = await evaluate_sommelier(db, item, pricing)
                await queue.put(
                    _sse_frame(
                        "item_sommelier",
                        {"index": idx, "sommelier": sommelier.model_dump(mode="json")},
                    )
                )

                # Automatic Double Check on stale cache or < 0.8x anomaly
                if pricing.price_status == "stale" or pricing.anomaly_triggered:
                    refreshed = await price_single_wine(
                        db,
                        item,
                        country_code=cc,
                        display_currency=target_currency,
                        force_refresh=True,
                        search_provider_override=x_search_provider,
                    )
                    await queue.put(
                        _sse_frame(
                            "item_double_checked",
                            {
                                "index": idx,
                                "reason": "anomaly_below_0_8x"
                                if pricing.anomaly_triggered
                                else "stale_cache_refresh",
                                "pricing": refreshed.model_dump(mode="json"),
                            },
                        )
                    )

        async def runner() -> None:
            # Wave-based execution: Tier 1 first so top estates appear immediately
            for tier_wave in (1, 2, 3):
                wave_pairs = [
                    (i, it) for i, it in enumerate(ordered_items) if it.tier == tier_wave
                ]
                if wave_pairs:
                    await asyncio.gather(*(process_one(i, it) for i, it in wave_pairs))
            await queue.put(None)

        producer_task = asyncio.create_task(runner())
        try:
            while True:
                frame = await queue.get()
                if frame is None:
                    break
                yield frame
            yield _sse_frame("completed", {"total_processed": len(ordered_items)})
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
    x_search_provider: str | None = Header(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WinePricingResult:
    """Manual live Double Check that bypasses cache and refreshes wine_price_snapshots."""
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
        raw_text=f"{wine_row.official_name_fr} {vintage_row.vintage}",
        official_name_fr=wine_row.official_name_fr,
        display_name_cn=wine_row.display_name_cn or wine_row.official_name_fr,
        producer=wine_row.producer,
        region=wine_row.region if wine_row.region in ("burgundy", "bordeaux", "champagne") else "other",  # type: ignore[arg-type]
        vintage=vintage_row.vintage,
        bottle_size_ml=vintage_row.bottle_size_ml,
        champagne_edition=vintage_row.champagne_edition or None,
        tier=wine_row.tier,
        menu_price=menu_price,
        menu_currency=menu_currency,
        wine_vintage_id=vintage_row.id,
    )
    return await price_single_wine(
        db,
        item,
        country_code=cc,
        display_currency=target_currency,
        force_refresh=True,
        search_provider_override=x_search_provider,
    )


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
    """Single-wine search (cache-first, live fallback). Free tier capped at <=30 ASCII or <=20 CJK."""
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
    sommelier = await evaluate_sommelier(db, target, pricing)

    return SingleWineSearchResponse(
        query=q.strip(),
        country_code=cc,
        parsed=target,
        pricing=pricing,
        sommelier=sommelier,
    )
