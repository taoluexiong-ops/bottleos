"""CLI runner for Gate 4: fetch live editorial RSS feeds into PostgreSQL editorial_feed_items."""

import asyncio
from dataclasses import asdict
import json

from app.db.session import AsyncSessionLocal
from app.services.editorial.rss_fetcher import sync_editorial_feeds


async def main() -> None:
    async with AsyncSessionLocal() as db:
        reports = await sync_editorial_feeds(db, max_per_source=10)
    total_ok = sum(1 for r in reports if r.status == "ok")
    total_rel = sum(r.relevant_items for r in reports)
    total_ins = sum(r.inserted_items for r in reports)
    print(
        json.dumps(
            {
                "sources_ok": f"{total_ok}/{len(reports)}",
                "total_relevant": total_rel,
                "total_inserted": total_ins,
                "per_source": [asdict(r) for r in reports],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
