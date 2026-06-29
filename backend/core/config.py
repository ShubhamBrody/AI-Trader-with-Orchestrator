"""Pydantic configuration models loaded from config.yaml + environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class UpstoxConfig(BaseModel):
    api_key: str = ""
    api_secret: str = ""
    redirect_uri: str = "http://localhost:8000/api/auth/callback"


class TradingConfig(BaseModel):
    capital: float = 100_000
    max_positions: int = 5
    max_per_trade_pct: float = 20.0
    daily_loss_limit_pct: float = 2.0
    per_trade_sl_pct: float = 1.0
    per_trade_target_pct: float = 2.0
    intraday_squareoff_time: str = "15:15"
    cooldown_after_losses_min: int = 3
    prefer_limit_orders: bool = True


class FnOConfig(BaseModel):
    enabled: bool = False
    max_lots: int = 1
    preferred_expiry: Literal["weekly", "monthly"] = "weekly"


class ScoutConfig(BaseModel):
    num_stocks: int = 5
    scan_time: str = "08:30"
    sectors: list[str] = Field(default_factory=lambda: ["NIFTY50", "BANKNIFTY"])


class RiskConfig(BaseModel):
    initial_confidence_threshold: float = 0.7
    min_risk_reward: float = 1.5
    charge_awareness: bool = True
    max_drawdown_pct: float = 5.0
    cooldown_consecutive_losses: int = 3


class AnalystConfig(BaseModel):
    candle_interval_sec: int = 60
    llm_analysis_interval_sec: int = 300
    indicators: list[str] = Field(
        default_factory=lambda: ["RSI", "MACD", "VWAP", "EMA", "BOLLINGER", "SUPERTREND"]
    )


class LLMConfig(BaseModel):
    ollama_model: str = "qwen3:8b"
    ollama_host: str = "http://localhost:11434"
    github_model: str = "gpt-4o-mini"
    github_token: str = ""


class RedisConfig(BaseModel):
    url: str = "redis://localhost:6379/0"


class LoggingConfig(BaseModel):
    level: str = "INFO"
    format: Literal["json", "text"] = "json"


class AppConfig(BaseModel):
    mode: Literal["sandbox", "live"] = "sandbox"
    upstox: UpstoxConfig = Field(default_factory=UpstoxConfig)
    trading: TradingConfig = Field(default_factory=TradingConfig)
    fno: FnOConfig = Field(default_factory=FnOConfig)
    scout: ScoutConfig = Field(default_factory=ScoutConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    analyst: AnalystConfig = Field(default_factory=AnalystConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    redis: RedisConfig = Field(default_factory=RedisConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)

    @property
    def is_sandbox(self) -> bool:
        return self.mode == "sandbox"

    @property
    def max_trade_amount(self) -> float:
        return self.trading.capital * (self.trading.max_per_trade_pct / 100)

    @property
    def daily_loss_limit(self) -> float:
        return self.trading.capital * (self.trading.daily_loss_limit_pct / 100)


def _resolve_env_vars(data: dict | list | str) -> dict | list | str:
    """Recursively resolve ${ENV_VAR} placeholders in config values."""
    if isinstance(data, dict):
        return {k: _resolve_env_vars(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_resolve_env_vars(item) for item in data]
    if isinstance(data, str) and data.startswith("${") and data.endswith("}"):
        env_key = data[2:-1]
        return os.getenv(env_key, "")
    return data


def load_config(config_path: str | Path | None = None) -> AppConfig:
    """Load config from YAML file, resolving environment variable placeholders."""
    if config_path is None:
        config_path = Path(__file__).parent.parent / "config.yaml"
    config_path = Path(config_path)

    if not config_path.exists():
        return AppConfig()

    with open(config_path, "r") as f:
        raw = yaml.safe_load(f) or {}

    resolved = _resolve_env_vars(raw)
    return AppConfig.model_validate(resolved)


# Singleton — loaded once at startup
_config: AppConfig | None = None


def get_config() -> AppConfig:
    global _config
    if _config is None:
        from dotenv import load_dotenv

        load_dotenv()
        _config = load_config()
    return _config


def reset_config() -> None:
    """Reset cached config (useful for testing)."""
    global _config
    _config = None
