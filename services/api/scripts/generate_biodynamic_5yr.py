"""Pre-generate 5 years (2026-01-01 to 2031-01-01 UTC) of Maria Thun biodynamic schedule."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import delete

from app.db.models import BiodynamicSchedule
from app.db.session import AsyncSessionLocal
from app.services.biodynamic.calculator import generate_biodynamic_schedule


async def main() -> None:
    start_utc = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    end_utc = datetime(2031, 1, 1, 0, 0, tzinfo=UTC)
    intervals = generate_biodynamic_schedule(start_utc, end_utc, step_minutes=15)

    async with AsyncSessionLocal() as session:
        await session.execute(delete(BiodynamicSchedule))
        session.add_all(
            [
                BiodynamicSchedule(
                    start_time_utc=iv.start_time_utc,
                    end_time_utc=iv.end_time_utc,
                    day_type=iv.day_type,
                    zodiac_sign=iv.zodiac_sign,
                )
                for iv in intervals
            ]
        )
        await session.commit()

    print(f"Seeded {len(intervals)} biodynamic intervals (2026-2031 UTC).")


if __name__ == "__main__":
    asyncio.run(main())
