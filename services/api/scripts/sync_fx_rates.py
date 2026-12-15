"""CLI script to sync live daily FX rates from Frankfurter API into PostgreSQL fx_rate_cache."""

import asyncio
import json

from app.db.session import AsyncSessionLocal
from app.services.pricing.fx import refresh_fx_rates


async def main() -> None:
    async with AsyncSessionLocal() as db:
        snap = await refresh_fx_rates(db)
    print(json.dumps(snap, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
