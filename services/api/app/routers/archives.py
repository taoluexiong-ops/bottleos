import csv
import io
import json
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.entitlements import can_access_archive
from app.db.models import BiodynamicSchedule, UserTastingArchive, Wine, WineVintage
from app.db.session import get_db
from app.services.biodynamic.calculator import evaluate_biodynamic_at
from app.services.ingest.parser import parse_wine_input
from app.services.pricing.engine import price_single_wine
from app.services.sommelier.evaluator import evaluate_sommelier

router = APIRouter(prefix="/api/v1/archives", tags=["archives"])


class ArchiveCreateIn(BaseModel):
    wine_vintage_id: UUID | None = None
    wine_query: str | None = None
    country_code: str = "CN"
    photo_url: str | None = None
    consumed_at: datetime | None = None
    paid_price: float | None = None
    paid_currency: str | None = None
    user_rating: float | None = Field(default=None, ge=0.0, le=100.0)
    user_notes: str | None = None


class ArchiveUpdateIn(BaseModel):
    consumed_at: datetime | None = None
    paid_price: float | None = None
    paid_currency: str | None = None
    user_rating: float | None = Field(default=None, ge=0.0, le=100.0)
    user_notes: str | None = None


class ArchiveItemOut(BaseModel):
    id: UUID
    wine_vintage_id: UUID
    official_name_fr: str
    display_name_cn: str
    region: str
    vintage: str
    bottle_size_ml: int
    photo_url: str | None
    consumed_at: str
    biodynamic_day_type: str
    paid_price: float | None
    paid_currency: str | None
    market_ref_price_snapshot: float | None
    user_rating: float | None
    user_notes: str | None
    insights_snapshot: str | None
    created_at: str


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


def _serialize_archive(
    archive: UserTastingArchive,
    wine: Wine,
    vintage: WineVintage,
) -> ArchiveItemOut:
    return ArchiveItemOut(
        id=archive.id,
        wine_vintage_id=archive.wine_vintage_id,
        official_name_fr=wine.official_name_fr,
        display_name_cn=wine.display_name_cn or wine.official_name_fr,
        region=wine.region,
        vintage=vintage.vintage,
        bottle_size_ml=vintage.bottle_size_ml,
        photo_url=archive.photo_url,
        consumed_at=archive.consumed_at.astimezone(UTC).isoformat(),
        biodynamic_day_type=archive.biodynamic_day_type,
        paid_price=float(archive.paid_price) if archive.paid_price is not None else None,
        paid_currency=archive.paid_currency,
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
        .order_by(UserTastingArchive.consumed_at.desc())
    )
    if region:
        stmt = stmt.where(Wine.region == region.lower())
    if vintage:
        stmt = stmt.where(WineVintage.vintage == vintage)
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
            or (r.user_notes and needle in r.user_notes.lower())
        ]
    return results


@router.get("/export")
async def export_archives(
    fmt: str = Query(default="json", pattern="^(json|csv)$"),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    items = await list_archives(
        region=None,
        vintage=None,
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
            "official_name_fr",
            "display_name_cn",
            "region",
            "vintage",
            "bottle_size_ml",
            "consumed_at",
            "biodynamic_day_type",
            "paid_price",
            "paid_currency",
            "market_ref_price_snapshot",
            "user_rating",
            "user_notes",
        ]
    )
    for i in items:
        writer.writerow(
            [
                i.official_name_fr,
                i.display_name_cn,
                i.region,
                i.vintage,
                i.bottle_size_ml,
                i.consumed_at,
                i.biodynamic_day_type,
                i.paid_price or "",
                i.paid_currency or "",
                i.market_ref_price_snapshot or "",
                i.user_rating or "",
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
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ArchiveItemOut:
    if not can_access_archive(user.tier):
        raise HTTPException(status_code=403, detail="个人 Archive 功能仅限内测（Beta）与 Pro 会员")

    vintage_id = body.wine_vintage_id
    market_ref: Decimal | None = None
    insights_text: str | None = None

    if vintage_id is None:
        if not body.wine_query:
            raise HTTPException(status_code=400, detail="请提供 wine_vintage_id 或 wine_query")
        parsed_items, _, _ = await parse_wine_input(
            db,
            raw_text=body.wine_query,
            country_code=body.country_code,
            llm_provider_override="mock",
        )
        if not parsed_items or parsed_items[0].wine_vintage_id is None:
            raise HTTPException(status_code=404, detail="未能识别酒款")
        target = parsed_items[0]
        vintage_id = target.wine_vintage_id
        pricing = await price_single_wine(
            db, target, country_code=body.country_code, search_provider_override="mock"
        )
        sommelier = await evaluate_sommelier(db, target, pricing)
        if pricing.market_avg_price is not None:
            market_ref = Decimal(str(pricing.market_avg_price))
        insights_text = sommelier.concise_insights

    vintage_row = (
        await db.execute(select(WineVintage).where(WineVintage.id == vintage_id))
    ).scalar_one_or_none()
    if vintage_row is None:
        raise HTTPException(status_code=404, detail="Wine vintage not found")

    wine_row = (
        await db.execute(select(Wine).where(Wine.id == vintage_row.wine_id))
    ).scalar_one()

    consumed_at = (body.consumed_at or datetime.now(UTC)).astimezone(UTC)
    bio_day = await _lookup_biodynamic_type(db, consumed_at)

    archive = UserTastingArchive(
        user_id=user.user_id,
        wine_vintage_id=vintage_row.id,
        photo_url=body.photo_url,
        consumed_at=consumed_at,
        biodynamic_day_type=bio_day,
        paid_price=Decimal(str(body.paid_price)) if body.paid_price is not None else None,
        paid_currency=body.paid_currency,
        market_ref_price_snapshot=market_ref,
        user_rating=body.user_rating,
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

    if body.consumed_at is not None:
        archive.consumed_at = body.consumed_at.astimezone(UTC)
        archive.biodynamic_day_type = await _lookup_biodynamic_type(db, archive.consumed_at)
    if body.paid_price is not None:
        archive.paid_price = Decimal(str(body.paid_price))
    if body.paid_currency is not None:
        archive.paid_currency = body.paid_currency
    if body.user_rating is not None:
        archive.user_rating = body.user_rating
    if body.user_notes is not None:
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
