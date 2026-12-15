"""Live daily FX rate service for the 9 launch markets (USD base, powered by Frankfurter API)."""

from datetime import UTC, datetime
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FxRateCache

SUPPORTED_CURRENCIES: tuple[str, ...] = ("USD", "CNY", "HKD", "GBP", "EUR", "CHF", "JPY", "SGD")
FRANKFURTER_URL = "https://api.frankfurter.dev/v1/latest"

# Baseline fallback FX rates relative to 1 USD (used if DB & Frankfurter are both unreachable)
USD_RATES: dict[str, float] = {
    "USD": 1.0,
    "CNY": 7.25,
    "HKD": 7.78,
    "GBP": 0.79,
    "EUR": 0.92,
    "CHF": 0.88,
    "JPY": 152.0,
    "SGD": 1.34,
}

FX_META: dict[str, str] = {
    "source": "static_fallback",
    "as_of_date": "2026-12-01",
}


def convert_currency(amount: float, from_currency: str, to_currency: str) -> float:
    src = from_currency.upper()
    dst = to_currency.upper()
    if src == dst:
        return round(amount, 2)
    src_rate = USD_RATES.get(src, 1.0)
    dst_rate = USD_RATES.get(dst, 1.0)
    usd_value = amount / src_rate
    return round(usd_value * dst_rate, 2)


def get_fx_snapshot() -> dict[str, object]:
    """Return current rates along with provenance source and as-of date."""
    return {
        "base": "USD",
        "source": FX_META["source"],
        "as_of_date": FX_META["as_of_date"],
        "rates": {cur: USD_RATES[cur] for cur in SUPPORTED_CURRENCIES},
    }


async def load_fx_rates_from_db(db: AsyncSession) -> bool:
    """Hydrate in-memory USD_RATES from PostgreSQL fx_rate_cache if present."""
    rows = (await db.execute(select(FxRateCache))).scalars().all()
    if not rows:
        return False
    latest_date = ""
    latest_source = "db_cache"
    for r in rows:
        cur = r.currency.upper()
        if cur in USD_RATES and float(r.rate_per_usd) > 0:
            USD_RATES[cur] = float(r.rate_per_usd)
            if r.as_of_date >= latest_date:
                latest_date = r.as_of_date
                latest_source = r.source
    if latest_date:
        FX_META["source"] = latest_source
        FX_META["as_of_date"] = latest_date
    return True


async def refresh_fx_rates(db: AsyncSession | None = None, *, timeout: float = 10.0) -> dict[str, object]:
    """
    Fetch live daily FX rates from Frankfurter API (free, zero API key) and persist to fx_rate_cache.
    Falls back cleanly to DB cache or static baseline if upstream is unreachable.
    """
    symbols = ",".join(c for c in SUPPORTED_CURRENCIES if c != "USD")
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(
                FRANKFURTER_URL,
                params={"base": "USD", "symbols": symbols},
                headers={"User-Agent": "BottleOS/1.0"},
            )
            resp.raise_for_status()
            payload = resp.json()
        rates = payload.get("rates") or {}
        as_of = str(payload.get("date") or datetime.now(UTC).strftime("%Y-%m-%d"))
        updated: dict[str, float] = {"USD": 1.0}
        for cur in SUPPORTED_CURRENCIES:
            if cur == "USD":
                continue
            val = rates.get(cur)
            if isinstance(val, (int, float)) and val > 0:
                updated[cur] = float(val)
        if len(updated) >= 7:
            USD_RATES.update(updated)
            FX_META["source"] = "frankfurter"
            FX_META["as_of_date"] = as_of
            if db is not None:
                now_ts = datetime.now(UTC)
                for cur, rate in updated.items():
                    stmt = (
                        insert(FxRateCache)
                        .values(
                            currency=cur,
                            rate_per_usd=Decimal(str(rate)),
                            source="frankfurter",
                            as_of_date=as_of,
                            updated_at=now_ts,
                        )
                        .on_conflict_do_update(
                            index_elements=["currency"],
                            set_={
                                "rate_per_usd": Decimal(str(rate)),
                                "source": "frankfurter",
                                "as_of_date": as_of,
                                "updated_at": now_ts,
                            },
                        )
                    )
                    await db.execute(stmt)
                await db.commit()
    except Exception:
        if db is not None:
            await load_fx_rates_from_db(db)
    return get_fx_snapshot()
