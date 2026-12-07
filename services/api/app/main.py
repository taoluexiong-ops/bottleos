from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import archives, biodynamic, feed, health, ingest, wines

settings = get_settings()

app = FastAPI(
    title="BottleOS API",
    version="0.1.0",
    description="AI-Native Fine Wine Pricing & Sommelier OS Backend",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(biodynamic.router)
app.include_router(ingest.router)
app.include_router(wines.router)
app.include_router(archives.router)
app.include_router(feed.router)
