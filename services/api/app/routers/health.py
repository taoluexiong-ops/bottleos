from fastapi import APIRouter, Depends
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db
from app.gateway.llm_router import LLMGateway

router = APIRouter(prefix="/api/v1", tags=["health"])


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)) -> dict[str, object]:
    settings = get_settings()
    db_status = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        db_status = f"error: {exc.__class__.__name__}"

    redis_status = "ok"
    try:
        r = Redis.from_url(settings.redis_url, socket_connect_timeout=1.5)
        await r.ping()
        await r.aclose()
    except Exception as exc:  # noqa: BLE001
        redis_status = f"error: {exc.__class__.__name__}"

    gateway = LLMGateway(settings)
    return {
        "status": "ok" if db_status == "ok" and redis_status == "ok" else "degraded",
        "environment": settings.app_env,
        "llm_default_provider": settings.llm_default_provider,
        "llm_providers_configured": gateway.available_providers(),
        "search_default_provider": settings.search_default_provider,
        "database": db_status,
        "redis": redis_status,
    }
