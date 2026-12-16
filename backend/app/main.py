from contextlib import asynccontextmanager
from pathlib import Path
from app.api import hardware
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import (
    ai_endpoints,
    auth,
    billing_payments,
    devices,
    feedback_analytics,
    menu,
    onboarding_employees,
    orders_kitchen,
    tables_sessions,
    websockets,
)
from app.config import get_settings
from app.database.schema_sync import ensure_v1_1_schema
from app.database.seed import seed_database
from app.database.session import AsyncSessionLocal, Base, async_engine
from app.realtime.ws_manager import ws_manager

settings = get_settings()
UPLOADS_DIR = Path(__file__).resolve().parent.parent / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(ensure_v1_1_schema)
    if settings.is_demo_mode or settings.APP_ENV.lower() != "production":
        async with AsyncSessionLocal() as session:
            await seed_database(session)
    yield


app = FastAPI(
    title="NEUAURA V1.1 Platform API",
    description="AI-powered wearable restaurant service and intelligence platform",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

app.include_router(auth.router)
app.include_router(onboarding_employees.router)
app.include_router(devices.router)
app.include_router(tables_sessions.router)
app.include_router(menu.router)
app.include_router(ai_endpoints.router)
app.include_router(orders_kitchen.router)
app.include_router(billing_payments.router)
app.include_router(feedback_analytics.router)
app.include_router(websockets.router)

app.include_router(auth.router)
app.include_router(devices.router)
app.include_router(tables_sessions.router)
app.include_router(menu.router)
app.include_router(ai_endpoints.router)

app.include_router(hardware.router)

@app.get("/api/health", tags=["System"])
async def health_check():
    return {
        "status": "ok",
        "product": "NEUAURA",
        "version": "1.1.0",
        "mode": settings.NEUAURA_MODE,
        "currency": settings.DEFAULT_CURRENCY,
        "timezone": settings.DEFAULT_TIMEZONE,
        "integrations": {
            "database": "sqlite" if settings.DATABASE_URL.startswith("sqlite") else "postgresql",
            "speech": "sarvam" if settings.SARVAM_API_KEY else "demo_local",
            "llm": "gemini" if settings.GEMINI_API_KEY else ("openai" if settings.OPENAI_API_KEY else "deterministic_nlp"),
            "pos": settings.POS_PROVIDER,
            "payment": settings.PAYMENT_PROVIDER,
        },
        "websocket_connections": ws_manager.stats(),
    }
