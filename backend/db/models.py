"""SQLModel database models for trade logging and experience tracking."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlmodel import Field, SQLModel, JSON, Column


class Trade(SQLModel, table=True):
    """Record of every trade executed by the system."""
    __tablename__ = "trades"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str = Field(index=True)
    instrument_token: str = Field(index=True)
    symbol: str = ""
    transaction_type: str  # BUY or SELL
    product: str  # I or D
    order_type: str  # MARKET, LIMIT, SL, SL-M
    quantity: int
    price: float
    trigger_price: float = 0.0
    average_price: float = 0.0
    status: str = "PENDING"  # PENDING, FILLED, REJECTED, CANCELLED
    tag: str = ""

    # Signal metadata
    signal_action: str = ""  # The signal that triggered this trade
    signal_confidence: float = 0.0
    signal_reasoning: str = ""

    # Charges
    estimated_charges: float = 0.0
    actual_charges: float = 0.0

    # P&L (populated after position close)
    realized_pnl: float = 0.0
    is_closed: bool = False

    # Timestamps
    created_at: datetime = Field(default_factory=datetime.now)
    filled_at: datetime | None = None
    closed_at: datetime | None = None


class DailyPerformance(SQLModel, table=True):
    """Daily aggregate trading performance."""
    __tablename__ = "daily_performance"

    id: int | None = Field(default=None, primary_key=True)
    date: str = Field(index=True, unique=True)  # YYYY-MM-DD
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    gross_pnl: float = 0.0
    total_charges: float = 0.0
    net_pnl: float = 0.0
    capital_start: float = 0.0
    capital_end: float = 0.0
    max_drawdown: float = 0.0
    win_rate: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    best_trade_pnl: float = 0.0
    worst_trade_pnl: float = 0.0
    stocks_traded: str = ""  # Comma-separated symbols
    created_at: datetime = Field(default_factory=datetime.now)


class PatternOutcome(SQLModel, table=True):
    """Track pattern and indicator combo → trade outcome for experience learning."""
    __tablename__ = "pattern_outcomes"

    id: int | None = Field(default=None, primary_key=True)
    pattern_name: str = Field(index=True)
    indicator_context: str = ""  # e.g. "RSI<30,MACD_bullish_cross,above_VWAP"
    instrument_token: str = ""
    signal_action: str = ""  # BUY or SELL
    confidence: float = 0.0
    outcome: str = ""  # WIN, LOSS, BREAKEVEN
    pnl: float = 0.0
    pnl_pct: float = 0.0
    entry_price: float = 0.0
    exit_price: float = 0.0
    duration_seconds: int = 0
    created_at: datetime = Field(default_factory=datetime.now)


class AgentDecision(SQLModel, table=True):
    """Log of every AI agent decision for audit and review."""
    __tablename__ = "agent_decisions"

    id: int | None = Field(default=None, primary_key=True)
    agent_name: str = Field(index=True)
    decision_type: str  # STOCK_PICK, SIGNAL, RISK_CHECK, ORDER, SQUAREOFF
    instrument_token: str = ""
    action: str = ""
    reasoning: str = ""
    data_snapshot: str = ""  # JSON blob
    approved: bool = True
    rejection_reason: str = ""
    created_at: datetime = Field(default_factory=datetime.now)


class StockPick(SQLModel, table=True):
    """Daily stock picks from the Scout agent."""
    __tablename__ = "stock_picks"

    id: int | None = Field(default=None, primary_key=True)
    date: str = Field(index=True)  # YYYY-MM-DD
    rank: int  # 1-5
    symbol: str
    instrument_token: str
    reasoning: str = ""
    screener_score: float = 0.0
    llm_score: float = 0.0
    final_score: float = 0.0
    outcome_pnl: float = 0.0  # Populated at EOD
    created_at: datetime = Field(default_factory=datetime.now)
