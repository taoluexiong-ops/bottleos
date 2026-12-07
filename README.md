# BottleOS

AI-Native Fine Wine Pricing & Sommelier OS (Burgundy · Bordeaux · Champagne).

## Quick Start (Local Development)

```bash
# 1. Start local PostgreSQL 16 (pgvector) & Redis 7
docker compose -f infra/docker-compose.yml up -d

# 2. Backend (FastAPI)
cd services/api
.venv/bin/alembic upgrade head
.venv/bin/python -m scripts.generate_biodynamic_5yr
.venv/bin/python -m scripts.seed_vintage_charts
.venv/bin/uvicorn app.main:app --reload --port 8000

# 3. Frontend (Next.js 15 PWA)
pnpm install
pnpm dev:web
```
