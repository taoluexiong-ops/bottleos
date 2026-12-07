from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entitlements import COUNTRY_TIMEZONES
from app.db.models import BiodynamicSchedule
from app.db.session import get_db
from app.services.biodynamic.calculator import generate_biodynamic_schedule

router = APIRouter(prefix="/api/v1/biodynamic", tags=["biodynamic"])

DAY_TYPE_CN: dict[str, str] = {
    "fruit": "果日",
    "flower": "花日",
    "leaf": "叶日",
    "root": "根日",
    "unfavorable": "节点日",
}


class BiodynamicSlotOut(BaseModel):
    start_time_local: str
    end_time_local: str
    start_time_utc: str
    end_time_utc: str
    day_type: str
    zodiac_sign: str


class BiodynamicCalendarOut(BaseModel):
    country_code: str
    timezone: str
    current: BiodynamicSlotOut | None
    next_transition: BiodynamicSlotOut | None
    summary_banner: str
    slots: list[BiodynamicSlotOut]


def _format_slot(
    start_utc: datetime,
    end_utc: datetime,
    day_type: str,
    zodiac_sign: str,
    tz: ZoneInfo,
) -> BiodynamicSlotOut:
    s_utc = start_utc.astimezone(UTC)
    e_utc = end_utc.astimezone(UTC)
    return BiodynamicSlotOut(
        start_time_local=s_utc.astimezone(tz).isoformat(),
        end_time_local=e_utc.astimezone(tz).isoformat(),
        start_time_utc=s_utc.isoformat(),
        end_time_utc=e_utc.isoformat(),
        day_type=day_type,
        zodiac_sign=zodiac_sign,
    )


@router.get("/calendar", response_model=BiodynamicCalendarOut)
async def get_biodynamic_calendar(
    country_code: str = Query(default="CN", min_length=2, max_length=2),
    days: int = Query(default=7, ge=1, le=35),
    at_utc: datetime | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> BiodynamicCalendarOut:
    cc = country_code.upper()
    if cc not in COUNTRY_TIMEZONES:
        raise HTTPException(status_code=400, detail=f"Unsupported country_code: {cc}")

    tz_name = COUNTRY_TIMEZONES[cc]
    tz = ZoneInfo(tz_name)
    now_utc = (at_utc or datetime.now(UTC)).astimezone(UTC)
    end_utc = now_utc + timedelta(days=days)

    stmt = (
        select(BiodynamicSchedule)
        .where(
            and_(
                BiodynamicSchedule.end_time_utc > now_utc,
                BiodynamicSchedule.start_time_utc < end_utc,
            )
        )
        .order_by(BiodynamicSchedule.start_time_utc.asc())
    )
    rows = (await db.execute(stmt)).scalars().all()

    if rows:
        slots = [
            _format_slot(r.start_time_utc, r.end_time_utc, r.day_type, r.zodiac_sign, tz)
            for r in rows
        ]
    else:
        computed = generate_biodynamic_schedule(now_utc - timedelta(hours=12), end_utc)
        slots = [
            _format_slot(c.start_time_utc, c.end_time_utc, c.day_type, c.zodiac_sign, tz)
            for c in computed
            if c.end_time_utc > now_utc
        ]

    current = slots[0] if slots else None
    next_transition = slots[1] if len(slots) > 1 else None

    summary_banner = ""
    if current:
        cur_cn = DAY_TYPE_CN.get(current.day_type, current.day_type)
        end_local = datetime.fromisoformat(current.end_time_local)
        now_local = now_utc.astimezone(tz)
        if end_local.date() == now_local.date() and next_transition:
            next_cn = DAY_TYPE_CN.get(next_transition.day_type, next_transition.day_type)
            summary_banner = f"{cur_cn} · 至 {end_local.strftime('%H:%M')}，随后转{next_cn}"
        elif next_transition:
            next_cn = DAY_TYPE_CN.get(next_transition.day_type, next_transition.day_type)
            summary_banner = (
                f"{cur_cn} · 至 {end_local.strftime('%m/%d %H:%M')}，随后转{next_cn}"
            )
        else:
            summary_banner = cur_cn

    return BiodynamicCalendarOut(
        country_code=cc,
        timezone=tz_name,
        current=current,
        next_transition=next_transition,
        summary_banner=summary_banner,
        slots=slots,
    )
