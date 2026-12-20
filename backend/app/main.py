"""FinTrack AI FastAPI Application Entrypoint."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import FRONTEND_DIR, settings
from app.database import db_manager
from app.routers import analytics, assistant, auth, categories, confirmations, ingest, transactions
from app.services.ocr_service import get_ocr_engine_status
from app.services.voice_service import get_voice_engine_status


def _redact_uri(uri: str) -> str:
    return re.sub(r"://([^:@/]+):([^@/]+)@", r"://\1:***@", uri)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if db_manager.is_mock:
        await db_manager.init_indexes()
        print("[FinTrack AI] Database mode: IN-MEMORY MOCK DB (USE_MOCK_DB=true)")
    else:
        safe_uri = _redact_uri(settings.mongodb_uri)
        try:
            await db_manager.get_db().command("ping")
            await db_manager.init_indexes()
            print(f"[FinTrack AI] Database mode: MONGODB connected ({safe_uri} / {settings.mongodb_db})")
        except Exception as exc:
            print(f"[FinTrack AI] ERROR connecting to MongoDB ({safe_uri}): {exc}")
            raise
    if settings.qwen_api_url:
        print(
            f"[FinTrack AI] Qwen API: {settings.qwen_api_url} "
            f"(key configured: {bool(settings.qwen_api_key)})"
        )
    yield
    await db_manager.close()


app = FastAPI(
    title=settings.app_name,
    description="Unified AI Personal Finance Tracker with OCRia-nano 1.5, Whisper, and Rule-Based Classification",
    version="1.0.0",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=(origins != ["*"]),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(ingest.router)
app.include_router(transactions.router)
app.include_router(categories.router)
app.include_router(confirmations.router)
app.include_router(analytics.router)
app.include_router(assistant.router)


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "db_mode": "mock" if db_manager.is_mock else "mongodb",
        "ocr": get_ocr_engine_status(),
        "voice": get_voice_engine_status(),
    }


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    async def serve_spa() -> FileResponse:
        return FileResponse(str(FRONTEND_DIR / "index.html"))
