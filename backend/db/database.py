"""Database connection and initialization using SQLModel + aiosqlite."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlmodel import SQLModel, Session, create_engine, select

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent / "data" / "trader.db"
DB_URL = f"sqlite:///{DB_PATH}"

_engine = None


def get_engine():
    global _engine
    if _engine is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(DB_URL, echo=False)
    return _engine


def init_db() -> None:
    """Create all tables if they don't exist."""
    # Import models to register them
    from backend.db.models import Trade, DailyPerformance, PatternOutcome, AgentDecision, StockPick  # noqa: F401
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    logger.info("Database initialized at %s", DB_PATH)


def get_session() -> Session:
    return Session(get_engine())
