"""Shared test fixtures for the AI Trader test suite."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock, patch

import pytest
from sqlmodel import SQLModel, Session, create_engine

# Ensure the project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Set minimal env vars before any config import
os.environ.setdefault("UPSTOX_API_KEY", "test-api-key")
os.environ.setdefault("UPSTOX_API_SECRET", "test-api-secret")
os.environ.setdefault("UPSTOX_REDIRECT_URI", "http://localhost:8000/api/auth/callback")
os.environ.setdefault("GITHUB_TOKEN", "test-github-token")
os.environ.setdefault("TRADING_MODE", "sandbox")


# ── Database fixtures ──────────────────────────────────────


@pytest.fixture()
def test_engine(tmp_path):
    """Create a fresh in-memory SQLite engine for each test."""
    db_path = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_path}", echo=False)
    from backend.db.models import Trade, DailyPerformance, PatternOutcome, AgentDecision, StockPick  # noqa
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture()
def test_session(test_engine):
    """Provide a Session bound to the test engine."""
    with Session(test_engine) as session:
        yield session


@pytest.fixture()
def patch_db(test_engine, monkeypatch):
    """Patch the database module to use the test engine."""
    import backend.db.database as db_mod

    monkeypatch.setattr(db_mod, "_engine", test_engine)
    monkeypatch.setattr(db_mod, "get_engine", lambda: test_engine)


# ── Config fixtures ────────────────────────────────────────


@pytest.fixture()
def test_config():
    """Return a fresh AppConfig with test defaults."""
    from backend.core.config import AppConfig
    return AppConfig(
        mode="sandbox",
        upstox={"api_key": "test-api-key", "api_secret": "test-api-secret",
                "redirect_uri": "http://localhost:8000/api/auth/callback"},
        trading={"capital": 100_000, "max_positions": 5},
        llm={"github_token": "test-token"},
    )


@pytest.fixture()
def patch_config(test_config, monkeypatch):
    """Patch get_config() to return test_config."""
    import backend.core.config as cfg_mod
    monkeypatch.setattr(cfg_mod, "_config", test_config)


# ── Auth fixtures ──────────────────────────────────────────


@pytest.fixture()
def mock_auth():
    """Create a mock UpstoxAuth that appears authenticated."""
    from backend.upstox.auth import UpstoxAuth, TokenData
    auth = MagicMock(spec=UpstoxAuth)
    auth.is_authenticated = True
    auth._token = TokenData(
        access_token="test-token-123",
        expires_at=time.time() + 3600,
        is_valid=True,
    )
    auth.token = auth._token
    auth.get_login_url.return_value = (
        "https://api.upstox.com/v2/login/authorization/dialog"
        "?response_type=code&client_id=test-api-key"
        "&redirect_uri=http://localhost:8000/api/auth/callback"
    )
    auth.exchange_code = AsyncMock(return_value=TokenData(
        access_token="new-token-456",
        expires_at=time.time() + 20 * 3600,
        is_valid=True,
    ))
    auth.get_api_client.return_value = MagicMock()
    return auth


@pytest.fixture()
def mock_auth_unauthenticated():
    """Create a mock UpstoxAuth that is NOT authenticated."""
    from backend.upstox.auth import UpstoxAuth, TokenData
    auth = MagicMock(spec=UpstoxAuth)
    auth.is_authenticated = False
    auth._token = TokenData()
    auth.token = auth._token
    auth.get_login_url.return_value = "https://api.upstox.com/v2/login/authorization/dialog?response_type=code&client_id=test-api-key&redirect_uri=http://localhost:8000/api/auth/callback"
    return auth


@pytest.fixture()
def patch_auth(mock_auth, monkeypatch):
    """Patch get_upstox_auth() globally to return mock_auth."""
    import backend.upstox.auth as auth_mod
    monkeypatch.setattr(auth_mod, "_auth", mock_auth)
    monkeypatch.setattr(auth_mod, "get_upstox_auth", lambda: mock_auth)


@pytest.fixture()
def patch_auth_unauthenticated(mock_auth_unauthenticated, monkeypatch):
    """Patch get_upstox_auth() to return unauthenticated mock."""
    import backend.upstox.auth as auth_mod
    monkeypatch.setattr(auth_mod, "_auth", mock_auth_unauthenticated)
    monkeypatch.setattr(auth_mod, "get_upstox_auth", lambda: mock_auth_unauthenticated)


# ── Portfolio fixtures ─────────────────────────────────────


@pytest.fixture()
def sample_positions():
    from backend.upstox.portfolio import Position
    return [
        Position(
            instrument_token="NSE_EQ|INE002A01018",
            quantity=10,
            average_price=2500.0,
            last_price=2550.0,
            pnl=500.0,
            product="I",
            exchange="NSE",
            trading_symbol="RELIANCE",
        ),
        Position(
            instrument_token="NSE_EQ|INE467B01029",
            quantity=-5,
            average_price=1200.0,
            last_price=1180.0,
            pnl=100.0,
            product="I",
            exchange="NSE",
            trading_symbol="TATAMOTORS",
        ),
    ]


@pytest.fixture()
def sample_holdings():
    from backend.upstox.portfolio import Holding
    return [
        Holding(
            instrument_token="NSE_EQ|INE009A01021",
            quantity=50,
            average_price=3200.0,
            last_price=3400.0,
            pnl=10000.0,
            trading_symbol="INFY",
            isin="INE009A01021",
        ),
    ]


@pytest.fixture()
def sample_fund_margin():
    from backend.upstox.portfolio import FundMargin
    return FundMargin(
        available_margin=85000.0,
        used_margin=15000.0,
        total_balance=100000.0,
        payin_amount=100000.0,
    )


# ── FastAPI test client ───────────────────────────────────


@pytest.fixture()
def app(patch_config, patch_db):
    """Create a fresh FastAPI app with test config and test DB, no lifespan."""
    # Reset singletons so they pick up patched versions
    import backend.core.orchestrator as orch_mod
    import backend.db.trade_log as tl_mod

    orch_mod._orchestrator = None
    tl_mod._trade_log = None

    # Build the app WITHOUT the lifespan (which tries to start orchestrator + Redis)
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware

    test_app = FastAPI(title="AI Trader Test")

    test_app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    from backend.api.routes.auth import router as auth_router
    from backend.api.routes.dashboard import router as dashboard_router
    from backend.api.routes.agents import router as agents_router
    from backend.api.routes.trades import router as trades_router
    from backend.api.routes.settings import router as settings_router

    test_app.include_router(auth_router, prefix="/api/auth", tags=["Auth"])
    test_app.include_router(dashboard_router, prefix="/api/dashboard", tags=["Dashboard"])
    test_app.include_router(agents_router, prefix="/api/agents", tags=["Agents"])
    test_app.include_router(trades_router, prefix="/api/trades", tags=["Trades"])
    test_app.include_router(settings_router, prefix="/api/settings", tags=["Settings"])

    return test_app


@pytest.fixture()
def client(app):
    """Provide a TestClient for the FastAPI app."""
    from fastapi.testclient import TestClient
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
