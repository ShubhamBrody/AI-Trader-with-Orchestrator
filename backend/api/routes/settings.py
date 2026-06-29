"""Settings routes — view and update runtime config."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from backend.core.config import get_config
from backend.upstox.auth import get_upstox_auth

router = APIRouter()


class TradingSettingsUpdate(BaseModel):
    capital: float | None = None
    max_positions: int | None = None
    per_trade_sl_pct: float | None = None
    daily_loss_limit_pct: float | None = None
    initial_confidence_threshold: float | None = None
    min_risk_reward: float | None = None


class ModeUpdate(BaseModel):
    mode: Literal["sandbox", "live"]


@router.get("/")
async def get_settings():
    """Get current runtime settings."""
    cfg = get_config()
    return {
        "mode": cfg.mode,
        "trading": {
            "capital": cfg.trading.capital,
            "max_positions": cfg.trading.max_positions,
            "per_trade_sl_pct": cfg.trading.per_trade_sl_pct,
            "daily_loss_limit_pct": cfg.trading.daily_loss_limit_pct,
        },
        "risk": {
            "initial_confidence_threshold": cfg.risk.initial_confidence_threshold,
            "min_risk_reward": cfg.risk.min_risk_reward,
            "cooldown_consecutive_losses": cfg.risk.cooldown_consecutive_losses,
        },
        "scout": {
            "num_stocks": cfg.scout.num_stocks,
        },
        "analyst": {
            "candle_interval_sec": cfg.analyst.candle_interval_sec,
        },
        "llm": {
            "ollama_model": cfg.llm.ollama_model,
            "github_model": cfg.llm.github_model,
        },
    }


@router.patch("/trading")
async def update_trading_settings(update: TradingSettingsUpdate):
    """Hot-update trading parameters (in-memory only, not persisted to YAML)."""
    cfg = get_config()
    if update.capital is not None:
        cfg.trading.capital = update.capital
    if update.max_positions is not None:
        cfg.trading.max_positions = update.max_positions
    if update.per_trade_sl_pct is not None:
        cfg.trading.per_trade_sl_pct = update.per_trade_sl_pct
    if update.daily_loss_limit_pct is not None:
        cfg.trading.daily_loss_limit_pct = update.daily_loss_limit_pct
    if update.initial_confidence_threshold is not None:
        cfg.risk.initial_confidence_threshold = update.initial_confidence_threshold
    if update.min_risk_reward is not None:
        cfg.risk.min_risk_reward = update.min_risk_reward

    return {"status": "ok", "message": "Settings updated (in-memory)"}


@router.patch("/mode")
async def update_mode(update: ModeUpdate):
    """Switch between sandbox and live mode (in-memory, requires restart for full effect)."""
    cfg = get_config()
    cfg.mode = update.mode
    # Rebuild the Upstox API client so the SDK sees the new sandbox flag
    try:
        auth = get_upstox_auth()
        auth.rebuild_client()
    except Exception:
        pass  # auth may not be initialised yet
    return {"status": "ok", "mode": cfg.mode}
