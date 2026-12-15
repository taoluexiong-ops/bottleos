import csv
import io
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.entitlements import can_access_archive
from app.db.models import (
    BiodynamicSchedule,
    UserTastingArchive,
    UserWineSighting,
    Wine,
    WineVintage,
)
from app.db.session import get_db
from app.services.biodynamic.calculator import evaluate_biodynamic_at
from app.services.ingest.parser import parse_wine_input
from app.services.pricing.engine import price_single_wine
from app.services.pricing.fx import convert_currency
from app.services.sommelier.evaluator import evaluate_sommelier

router = APIRouter(prefix="/api/v1/archives", tags=["archives"])

ArchiveStatus = Literal["pending", "owned", "tasted"]


class ArchiveCreateIn(BaseModel):
    wine_vintage_id: UUID | None = None
    wine_query: str | None = None
    country_code: str = "CN"
    status: ArchiveStatus | None = None
    bottle_size_ml: int | None = Field(default=None, ge=187, le=15000)
    photo_url: str | None = None
    consumed_country: str | None = None
    consumed_at: datetime | None = None
    paid_price: float | None = None
    paid_currency: str | None = None
    source_menu_usd: float | None = None
    market_ref_price_snapshot: float | None = None
    user_rating: float | None = Field(default=None, ge=0.0, le=100.0)
    user_notes: str | None = None
    insights_snapshot: str | None = None


class ArchiveUpdateIn(BaseModel):
    status: ArchiveStatus | None = None
    bottle_size_ml: int | None = Field(default=None, ge=187, le=15000)
    consumed_country: str | None = None
    consumed_at: datetime | None = None
    paid_price: float | None = None
    paid_currency: str | None = None
    user_rating: float | None = Field(default=None, ge=0.0, le=100.0)
    user_notes: str | None = None


class ArchiveItemOut(BaseModel):
    id: UUID
    wine_vintage_id: UUID
    status: ArchiveStatus
    official_name_fr: str
    display_name_cn: str
    region: str
    vintage: str
    bottle_size_ml: int
    photo_url: str | None
    consumed_country: str | None
    consumed_at: str | None
    biodynamic_day_type: str | None
    paid_price: float | None
    paid_currency: str | None
    paid_usd: float | None
    source_menu_usd: float | None
    market_ref_price_snapshot: float | None
    user_rating: float | None
    user_notes: str | None
    insights_snapshot: str | None
    created_at: str


class SightingCreateIn(BaseModel):
    wine_id: UUID
    vintage: str = "NV"
    bottle_size_ml: int = 750
    source_label: str = "Wine List"
    country_code: str = "CN"
    raw_menu_price: float
    raw_menu_currency: str = "CNY"
    market_ref_750_usd: float | None = None


class SightingEntryOut(BaseModel):
    id: UUID
    date: str
    source_label: str
    country_code: str
    bottle_size_ml: int
    menu_price_750_usd: float
    raw_menu_price: float | None
    raw_menu_currency: str | None


class SightingGroupOut(BaseModel):
    wine_id: UUID
    official_name_fr: str
    display_name_cn: str
    region: str
    vintage: str
    avg_menu_750_usd: float
    min_menu_750_usd: float
    max_menu_750_usd: float
    market_ref_750_usd: float | None
    count: int
    latest_seen_at: str
    entries: list[SightingEntryOut]


async def _lookup_biodynamic_type(db: AsyncSession, at_utc: datetime) -> str:
    ts = at_utc.astimezone(UTC)
    row = (
        await db.execute(
            select(BiodynamicSchedule)
            .where(
                and_(
                    BiodynamicSchedule.start_time_utc <= ts,
                    BiodynamicSchedule.end_time_utc > ts,
                )
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if row:
        return row.day_type
    day_type, _ = evaluate_biodynamic_at(ts)
    return day_type


def _infer_archive_status(
    explicit: ArchiveStatus | None,
    consumed_at: datetime | None,
    user_rating: float | None,
    paid_price: float | None,
) -> ArchiveStatus:
    if explicit is not None:
        return explicit
    if consumed_at is not None or user_rating is not None:
        return "tasted"
    if paid_price is not None and paid_price > 0:
        return "owned"
    return "pending"


def _serialize_archive(
    archive: UserTastingArchive,
    wine: Wine,
    vintage: WineVintage,
) -> ArchiveItemOut:
    return ArchiveItemOut(
        id=archive.id,
        wine_vintage_id=archive.wine_vintage_id,
        status=archive.status if archive.status in ("pending", "owned", "tasted") else "pending",  # type: ignore[arg-type]
        official_name_fr=wine.official_name_fr,
        display_name_cn=wine.display_name_cn or wine.official_name_fr,
        region=wine.region,
        vintage=vintage.vintage,
        bottle_size_ml=archive.bottle_size_ml or vintage.bottle_size_ml,
        photo_url=archive.photo_url,
        consumed_country=archive.consumed_country,
        consumed_at=archive.consumed_at.astimezone(UTC).isoformat() if archive.consumed_at else None,
        biodynamic_day_type=archive.biodynamic_day_type,
        paid_price=float(archive.paid_price) if archive.paid_price is not None else None,
        paid_currency=archive.paid_currency,
        paid_usd=float(archive.paid_usd) if archive.paid_usd is not None else None,
        source_menu_usd=float(archive.source_menu_usd) if archive.source_menu_usd is not None else None,
        market_ref_price_snapshot=(
            float(archive.market_ref_price_snapshot)
            if archive.market_ref_price_snapshot is not None
            else None
        ),
        user_rating=archive.user_rating,
        user_notes=archive.user_notes,
        insights_snapshot=archive.insights_snapshot,
        created_at=archive.created_at.astimezone(UTC).isoformat(),
    )


@router.get("", response_model=list[ArchiveItemOut])
async def list_archives(
    region: str | None = Query(default=None),
    vintage: str | None = Query(default=None),
    status: ArchiveStatus | None = Query(default=None),
    biodynamic_day_type: str | None = Query(default=None),
    min_rating: float | None = Query(default=None),
    q: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ArchiveItemOut]:
    if not can_access_archive(user.tier):
        raise HTTPException(status_code=403, detail="个人 Archive 功能仅限内测（Beta）与 Pro 会员")

    stmt = (
        select(UserTastingArchive, Wine, WineVintage)
        .join(WineVintage, UserTastingArchive.wine_vintage_id == WineVintage.id)
        .join(Wine, WineVintage.wine_id == Wine.id)
        .where(UserTastingArchive.user_id == user.user_id)
        .order_by(desc(UserTastingArchive.created_at))
    )
    if region:
        stmt = stmt.where(Wine.region == region.lower())
    if vintage:
        stmt = stmt.where(WineVintage.vintage == vintage)
    if status:
        stmt = stmt.where(UserTastingArchive.status == status)
    if biodynamic_day_type:
        stmt = stmt.where(UserTastingArchive.biodynamic_day_type == biodynamic_day_type.lower())
    if min_rating is not None:
        stmt = stmt.where(UserTastingArchive.user_rating >= min_rating)

    rows = (await db.execute(stmt)).all()
    results = [_serialize_archive(a, w, v) for a, w, v in rows]
    if q:
        needle = q.strip().lower()
        results = [
            r
            for r in results
            if needle in r.official_name_fr.lower()
            or needle in r.display_name_cn.lower()
            or needle in r.vintage.lower()
            or (r.user_notes and needle in r.user_notes.lower())
        ]
    return results


@router.get("/sightings", response_model=list[SightingGroupOut])
async def list_sightings(
    region: str | None = Query(default=None),
    vintage: str | None = Query(default=None),
    q: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SightingGroupOut]:
    """List scanned wine sightings grouped by (wine_id, vintage) normalized to 750ml."""
    if not can_access_archive(user.tier):
        raise HTTPException(status_code=403, detail="个人 Archive 功能仅限内测（Beta）与 Pro 会员")

    stmt = (
        select(UserWineSighting, Wine)
        .join(Wine, UserWineSighting.wine_id == Wine.id)
        .where(UserWineSighting.user_id == user.user_id)
        .order_by(desc(UserWineSighting.seen_at))
    )
    if region:
        stmt = stmt.where(Wine.region == region.lower())
    if vintage:
        stmt = stmt.where(UserWineSighting.vintage == vintage)

    rows = (await db.execute(stmt)).all()
    grouped: dict[tuple[UUID, str], dict[str, object]] = {}
    for s, w in rows:
        key = (w.id, s.vintage)
        if key not in grouped:
            grouped[key] = {
                "wine": w,
                "vintage": s.vintage,
                "market_ref": float(s.market_ref_750_usd) if s.market_ref_750_usd is not None else None,
                "latest_seen_at": s.seen_at.astimezone(UTC).isoformat(),
                "entries": [],
            }
        entry_list: list[SightingEntryOut] = grouped[key]["entries"]  # type: ignore[assignment]
        entry_list.append(
            SightingEntryOut(
                id=s.id,
                date=s.seen_at.astimezone(UTC).strftime("%Y-%m-%d"),
                source_label=s.source_label,
                country_code=s.country_code,
                bottle_size_ml=s.bottle_size_ml,
                menu_price_750_usd=float(s.menu_price_750_usd),
                raw_menu_price=float(s.raw_menu_price) if s.raw_menu_price is not None else None,
                raw_menu_currency=s.raw_menu_currency,
            )
        )

    out: list[SightingGroupOut] = []
    for g in grouped.values():
        w: Wine = g["wine"]  # type: ignore[assignment]
        entries: list[SightingEntryOut] = g["entries"]  # type: ignore[assignment]
        if q:
            needle = q.strip().lower()
            if (
                needle not in w.official_name_fr.lower()
                and needle not in (w.display_name_cn or "").lower()
                and needle not in str(g["vintage"]).lower()
            ):
                continue
        prices = [e.menu_price_750_usd for e in entries]
        out.append(
            SightingGroupOut(
                wine_id=w.id,
                official_name_fr=w.official_name_fr,
                display_name_cn=w.display_name_cn or w.official_name_fr,
                region=w.region,
                vintage=str(g["vintage"]),
                avg_menu_750_usd=round(sum(prices) / len(prices), 2),
                min_menu_750_usd=round(min(prices), 2),
                max_menu_750_usd=round(max(prices), 2),
                market_ref_750_usd=g["market_ref"],  # type: ignore[arg-type]
                count=len(entries),
                latest_seen_at=str(g["latest_seen_at"]),
                entries=entries,
            )
        )
    return out


@router.post("/sightings", response_model=SightingEntryOut, status_code=201)
async def create_sighting(
    body: SightingCreateIn,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SightingEntryOut:
    """Record a scanned wine sighting normalized to 750ml USD baseline (skips null prices)."""
    if not can_access_archive(user.tier):
        raise HTTPException(status_code=403, detail="个人 Archive 功能仅限内测（Beta）与 Pro 会员")
    if body.raw_menu_price <= 0:
        raise HTTPException(status_code=400, detail="Sighting requires a positive menu price")

    size_factor = max(1, body.bottle_size_ml) / 750.0
    usd_raw = convert_currency(body.raw_menu_price, body.raw_menu_currency, "USD")
    usd_750 = round(usd_raw / size_factor, 2)

    row = UserWineSighting(
        user_id=user.user_id,
        wine_id=body.wine_id,
        vintage=body.vintage[:16],
        bottle_size_ml=body.bottle_size_ml,
        source_label=body.source_label[:200],
        country_code=body.country_code.upper()[:8],
        menu_price_750_usd=Decimal(str(usd_750)),
        raw_menu_price=Decimal(str(round(body.raw_menu_price, 2))),
        raw_menu_currency=body.raw_menu_currency.upper()[:8],
        market_ref_750_usd=(
            Decimal(str(round(body.market_ref_750_usd, 2)))
            if body.market_ref_750_usd is not None
            else None
        ),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return SightingEntryOut(
        id=row.id,
        date=row.seen_at.astimezone(UTC).strftime("%Y-%m-%d"),
        source_label=row.source_label,
        country_code=row.country_code,
        bottle_size_ml=row.bottle_size_ml,
        menu_price_750_usd=float(row.menu_price_750_usd),
        raw_menu_price=float(row.raw_menu_price) if row.raw_menu_price is not None else None,
        raw_menu_currency=row.raw_menu_currency,
    )


@router.get("/export")
async def export_archives(
    fmt: str = Query(default="json", pattern="^(json|csv)$"),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    items = await list_archives(
        region=None,
        vintage=None,
        status=None,
        biodynamic_day_type=None,
        min_rating=None,
        q=None,
        user=user,
        db=db,
    )
    if fmt == "json":
        payload = json.dumps([i.model_dump(mode="json") for i in items], ensure_ascii=False, indent=2)
        return Response(
            content=payload,
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="bottleos_archive.json"'},
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "status",
            "official_name_fr",
            "display_name_cn",
            "region",
            "vintage",
            "bottle_size_ml",
            "consumed_country",
            "consumed_at",
            "biodynamic_day_type",
            "paid_price",
            "paid_currency",
            "paid_usd",
            "market_ref_price_snapshot",
            "user_rating",
            "user_notes",
        ]
    )
    for i in items:
        writer.writerow(
            [
                i.status,
                i.official_name_fr,
                i.display_name_cn,
                i.region,
                i.vintage,
                i.bottle_size_ml,
                i.consumed_country or "",
                i.consumed_at or "",
                i.biodynamic_day_type or "",
                i.paid_price if i.paid_price is not None else "",
                i.paid_currency or "",
                i.paid_usd if i.paid_usd is not None else "",
                i.market_ref_price_snapshot if i.market_ref_price_snapshot is not None else "",
                i.user_rating if i.user_rating is not None else "",
                i.user_notes or "",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="bottleos_archive.csv"'},
    )


@router.post("", response_model=ArchiveItemOut, status_code=201)
async def create_archive(
    body: ArchiveCreateIn,
    x_llm_provider: str | None = Header(default=None),
    x_search_provider: str | None = Header(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ArchiveItemOut:
    if not can_access_archive(user.tier):
        raise HTTPException(status_code=403, detail="个人 Archive 功能仅限内测（Beta）与 Pro 会员")

    vintage_id = body.wine_vintage_id
    market_ref: Decimal | None = (
        Decimal(str(round(body.market_ref_price_snapshot, 2)))
        if body.market_ref_price_snapshot is not None
        else None
    )
    insights_text: str | None = body.insights_snapshot
    parsed_size_ml: int | None = None

    if vintage_id is None:
        if not body.wine_query:
            raise HTTPException(status_code=400, detail="请提供 wine_vintage_id 或 wine_query")
        parsed_items, _, _ = await parse_wine_input(
            db,
            raw_text=body.wine_query,
            country_code=body.country_code,
            llm_provider_override=x_llm_provider or "mock",
        )
        if not parsed_items or parsed_items[0].wine_vintage_id is None:
            raise HTTPException(status_code=404, detail="未能识别酒款")
        target = parsed_items[0]
        vintage_id = target.wine_vintage_id
        parsed_size_ml = target.bottle_size_ml
        if market_ref is None:
            pricing = await price_single_wine(
                db,
                target,
                country_code=body.country_code,
                display_currency=body.paid_currency,
                search_provider_override=x_search_provider,
            )
            sommelier = await evaluate_sommelier(db, target, pricing)
            if pricing.market_avg_price is not None:
                market_ref = Decimal(str(pricing.market_avg_price))
            if not insights_text:
                insights_text = sommelier.concise_insights

    vintage_row = (
        await db.execute(select(WineVintage).where(WineVintage.id == vintage_id))
    ).scalar_one_or_none()
    if vintage_row is None:
        raise HTTPException(status_code=404, detail="Wine vintage not found")

    wine_row = (
        await db.execute(select(Wine).where(Wine.id == vintage_row.wine_id))
    ).scalar_one()

    status = _infer_archive_status(body.status, body.consumed_at, body.user_rating, body.paid_price)
    consumed_at = body.consumed_at.astimezone(UTC) if body.consumed_at is not None else None
    bio_day = await _lookup_biodynamic_type(db, consumed_at) if consumed_at is not None else None

    paid_price_dec: Decimal | None = None
    paid_cur_out: str | None = None
    paid_usd_dec: Decimal | None = None
    if body.paid_price is not None and body.paid_price > 0 and status != "pending":
        paid_cur_out = (body.paid_currency or "CNY").upper()
        paid_price_dec = Decimal(str(round(body.paid_price, 2)))
        paid_usd_dec = Decimal(str(convert_currency(float(paid_price_dec), paid_cur_out, "USD")))

    archive = UserTastingArchive(
        user_id=user.user_id,
        wine_vintage_id=vintage_row.id,
        status=status,
        bottle_size_ml=body.bottle_size_ml or parsed_size_ml or vintage_row.bottle_size_ml or 750,
        photo_url=body.photo_url,
        consumed_country=(body.consumed_country.upper() if body.consumed_country else None),
        consumed_at=consumed_at,
        biodynamic_day_type=bio_day,
        paid_price=paid_price_dec,
        paid_currency=paid_cur_out,
        paid_usd=paid_usd_dec,
        source_menu_usd=(
            Decimal(str(round(body.source_menu_usd, 2))) if body.source_menu_usd is not None else None
        ),
        market_ref_price_snapshot=market_ref,
        user_rating=body.user_rating if status == "tasted" else None,
        user_notes=body.user_notes,
        insights_snapshot=insights_text or vintage_row.concise_insights,
    )
    db.add(archive)
    await db.commit()
    await db.refresh(archive)
    return _serialize_archive(archive, wine_row, vintage_row)


@router.patch("/{archive_id}", response_model=ArchiveItemOut)
async def update_archive(
    archive_id: UUID,
    body: ArchiveUpdateIn,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ArchiveItemOut:
    """
    #09: Uses body.model_fields_set so explicitly passing null (e.g. {"paid_price": null})
    clears the field, and updating bottle_size_ml persists cleanly.
    """
    if not can_access_archive(user.tier):
        raise HTTPException(status_code=403, detail="个人 Archive 功能仅限内测（Beta）与 Pro 会员")

    archive = (
        await db.execute(
            select(UserTastingArchive).where(
                UserTastingArchive.id == archive_id,
                UserTastingArchive.user_id == user.user_id,
            )
        )
    ).scalar_one_or_none()
    if archive is None:
        raise HTTPException(status_code=404, detail="Archive entry not found")

    fields = body.model_fields_set

    if "status" in fields and body.status is not None:
        archive.status = body.status
        if body.status == "pending":
            archive.paid_price = None
            archive.paid_currency = None
            archive.paid_usd = None
            archive.consumed_at = None
            archive.biodynamic_day_type = None
            archive.user_rating = None
        elif body.status == "owned":
            archive.consumed_at = None
            archive.biodynamic_day_type = None
            archive.user_rating = None

    if "bottle_size_ml" in fields and body.bottle_size_ml is not None:
        archive.bottle_size_ml = body.bottle_size_ml

    if "consumed_country" in fields:
        archive.consumed_country = body.consumed_country.upper() if body.consumed_country else None

    if "consumed_at" in fields:
        if body.consumed_at is None:
            archive.consumed_at = None
            archive.biodynamic_day_type = None
        else:
            archive.consumed_at = body.consumed_at.astimezone(UTC)
            archive.biodynamic_day_type = await _lookup_biodynamic_type(db, archive.consumed_at)
            if archive.status != "tasted":
                archive.status = "tasted"

    if "paid_price" in fields or "paid_currency" in fields:
        new_price = body.paid_price if "paid_price" in fields else (
            float(archive.paid_price) if archive.paid_price is not None else None
        )
        new_cur = body.paid_currency if "paid_currency" in fields else archive.paid_currency
        if new_price is None or new_price <= 0:
            archive.paid_price = None
            archive.paid_currency = None
            archive.paid_usd = None
        else:
            cur_code = (new_cur or "CNY").upper()
            archive.paid_price = Decimal(str(round(new_price, 2)))
            archive.paid_currency = cur_code
            archive.paid_usd = Decimal(str(convert_currency(float(archive.paid_price), cur_code, "USD")))
            if archive.status == "pending":
                archive.status = "owned"

    if "user_rating" in fields:
        archive.user_rating = body.user_rating

    if "user_notes" in fields:
        archive.user_notes = body.user_notes

    await db.commit()
    await db.refresh(archive)

    vintage_row = (
        await db.execute(select(WineVintage).where(WineVintage.id == archive.wine_vintage_id))
    ).scalar_one()
    wine_row = (
        await db.execute(select(Wine).where(Wine.id == vintage_row.wine_id))
    ).scalar_one()
    return _serialize_archive(archive, wine_row, vintage_row)


@router.delete("/{archive_id}", status_code=204)
async def delete_archive(
    archive_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    if not can_access_archive(user.tier):
        raise HTTPException(status_code=403, detail="个人 Archive 功能仅限内测（Beta）与 Pro 会员")

    archive = (
        await db.execute(
            select(UserTastingArchive).where(
                UserTastingArchive.id == archive_id,
                UserTastingArchive.user_id == user.user_id,
            )
        )
    ).scalar_one_or_none()
    if archive is None:
        raise HTTPException(status_code=404, detail="Archive entry not found")

    await db.delete(archive)
    await db.commit()
    return Response(status_code=204)
