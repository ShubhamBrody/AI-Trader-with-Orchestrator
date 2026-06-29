"""Trade log queries and experience tracking."""

from __future__ import annotations

import logging
from datetime import datetime

from sqlmodel import Session, select, func

from backend.db.database import get_session
from backend.db.models import Trade, DailyPerformance, PatternOutcome, AgentDecision, StockPick

logger = logging.getLogger(__name__)


class TradeLog:
    """Query interface for trade history and performance metrics."""

    def log_trade(self, trade: Trade) -> Trade:
        with get_session() as session:
            session.add(trade)
            session.commit()
            session.refresh(trade)
            return trade

    def update_trade(self, order_id: str, **kwargs) -> None:
        with get_session() as session:
            stmt = select(Trade).where(Trade.order_id == order_id)
            trade = session.exec(stmt).first()
            if trade:
                for k, v in kwargs.items():
                    setattr(trade, k, v)
                session.commit()

    def get_today_trades(self) -> list[Trade]:
        today = datetime.now().strftime("%Y-%m-%d")
        with get_session() as session:
            stmt = select(Trade).where(
                Trade.created_at >= datetime.strptime(today, "%Y-%m-%d")
            )
            return list(session.exec(stmt).all())

    def get_today_pnl(self) -> float:
        trades = self.get_today_trades()
        return sum(t.realized_pnl for t in trades if t.is_closed)

    def get_today_charges(self) -> float:
        trades = self.get_today_trades()
        return sum(t.actual_charges or t.estimated_charges for t in trades)

    def get_today_trade_count(self) -> int:
        return len(self.get_today_trades())

    def get_consecutive_losses(self) -> int:
        """Count consecutive losing trades from the most recent."""
        trades = self.get_today_trades()
        closed = [t for t in trades if t.is_closed]
        closed.sort(key=lambda t: t.closed_at or t.created_at, reverse=True)
        count = 0
        for t in closed:
            if t.realized_pnl < 0:
                count += 1
            else:
                break
        return count

    def log_agent_decision(
        self,
        agent_name: str,
        decision_type: str,
        instrument_token: str = "",
        action: str = "",
        reasoning: str = "",
        data_snapshot: str = "",
        approved: bool = True,
        rejection_reason: str = "",
    ) -> None:
        with get_session() as session:
            decision = AgentDecision(
                agent_name=agent_name,
                decision_type=decision_type,
                instrument_token=instrument_token,
                action=action,
                reasoning=reasoning,
                data_snapshot=data_snapshot,
                approved=approved,
                rejection_reason=rejection_reason,
            )
            session.add(decision)
            session.commit()

    def log_pattern_outcome(self, outcome: PatternOutcome) -> None:
        with get_session() as session:
            session.add(outcome)
            session.commit()

    def get_pattern_win_rate(self, pattern_name: str, min_samples: int = 10) -> float | None:
        """Get historical win rate for a specific pattern."""
        with get_session() as session:
            stmt = select(PatternOutcome).where(PatternOutcome.pattern_name == pattern_name)
            outcomes = list(session.exec(stmt).all())
            if len(outcomes) < min_samples:
                return None
            wins = sum(1 for o in outcomes if o.outcome == "WIN")
            return wins / len(outcomes)

    def get_pattern_stats(self) -> dict[str, dict]:
        """Get aggregated stats for all patterns."""
        with get_session() as session:
            stmt = select(PatternOutcome)
            outcomes = list(session.exec(stmt).all())

        stats: dict[str, dict] = {}
        for o in outcomes:
            if o.pattern_name not in stats:
                stats[o.pattern_name] = {"total": 0, "wins": 0, "losses": 0, "total_pnl": 0.0}
            stats[o.pattern_name]["total"] += 1
            if o.outcome == "WIN":
                stats[o.pattern_name]["wins"] += 1
            elif o.outcome == "LOSS":
                stats[o.pattern_name]["losses"] += 1
            stats[o.pattern_name]["total_pnl"] += o.pnl

        for name, s in stats.items():
            s["win_rate"] = s["wins"] / s["total"] if s["total"] > 0 else 0
        return stats

    def save_daily_performance(self, perf: DailyPerformance) -> None:
        with get_session() as session:
            # Upsert by date
            stmt = select(DailyPerformance).where(DailyPerformance.date == perf.date)
            existing = session.exec(stmt).first()
            if existing:
                for field in perf.model_fields:
                    if field != "id":
                        setattr(existing, field, getattr(perf, field))
                session.commit()
            else:
                session.add(perf)
                session.commit()

    def save_stock_pick(self, pick: StockPick) -> None:
        with get_session() as session:
            session.add(pick)
            session.commit()

    def get_today_picks(self) -> list[StockPick]:
        today = datetime.now().strftime("%Y-%m-%d")
        with get_session() as session:
            stmt = select(StockPick).where(StockPick.date == today).order_by(StockPick.rank)
            return list(session.exec(stmt).all())

    def get_recent_decisions(self, agent_name: str | None = None, limit: int = 50) -> list[AgentDecision]:
        with get_session() as session:
            stmt = select(AgentDecision).order_by(AgentDecision.created_at.desc()).limit(limit)
            if agent_name:
                stmt = stmt.where(AgentDecision.agent_name == agent_name)
            return list(session.exec(stmt).all())


_trade_log: TradeLog | None = None


def get_trade_log() -> TradeLog:
    global _trade_log
    if _trade_log is None:
        _trade_log = TradeLog()
    return _trade_log
