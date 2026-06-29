"""FastAPI application entry point for AI Trader."""

from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.core.config import get_config
from backend.core.orchestrator import get_orchestrator

# ── Logging ────────────────────────────────────────────────

def _setup_logging() -> None:
    cfg = get_config()
    level = getattr(logging, cfg.logging.level.upper(), logging.INFO)
    fmt = "%(asctime)s | %(levelname)-8s | %(name)-30s | %(message)s"
    logging.basicConfig(level=level, format=fmt, stream=sys.stdout)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

# ── Lifespan ───────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown hook."""
    _setup_logging()
    logger = logging.getLogger("main")
    logger.info("Starting AI Trader backend…")

    orchestrator = get_orchestrator()
    await orchestrator.start()

    yield  # App is running

    logger.info("Shutting down AI Trader backend…")
    await orchestrator.stop()

# ── App Factory ────────────────────────────────────────────

def create_app() -> FastAPI:
    app = FastAPI(
        title="AI Trader",
        version="0.1.0",
        description="Autonomous AI trading system with Upstox integration",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register routes (imported here to avoid circular deps)
    from backend.api.routes.auth import router as auth_router
    from backend.api.routes.dashboard import router as dashboard_router
    from backend.api.routes.agents import router as agents_router
    from backend.api.routes.trades import router as trades_router
    from backend.api.routes.settings import router as settings_router
    from backend.api.websocket import router as ws_router

    app.include_router(auth_router, prefix="/api/auth", tags=["Auth"])
    app.include_router(dashboard_router, prefix="/api/dashboard", tags=["Dashboard"])
    app.include_router(agents_router, prefix="/api/agents", tags=["Agents"])
    app.include_router(trades_router, prefix="/api/trades", tags=["Trades"])
    app.include_router(settings_router, prefix="/api/settings", tags=["Settings"])
    app.include_router(ws_router, tags=["WebSocket"])

    return app


app = create_app()

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
