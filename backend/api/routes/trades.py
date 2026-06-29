"""Trade routes — history, daily performance, and pattern stats."""

from __future__ import annotations

from fastapi import APIRouter, Query

from backend.db.trade_log import get_trade_log

router = APIRouter()


@router.get("/today")
async def today_trades():
    """All trades placed today."""
    trade_log = get_trade_log()
    trades = trade_log.get_today_trades()
    return {
        "trades": [
            {
                "id": t.id,
                "symbol": t.symbol,
                "instrument_token": t.instrument_token,
                "transaction_type": t.transaction_type,
                "quantity": t.quantity,
                "price": t.price,
                "average_price": t.average_price,
                "trigger_price": t.trigger_price,
                "realized_pnl": t.realized_pnl,
                "estimated_charges": t.estimated_charges,
                "actual_charges": t.actual_charges,
                "signal_confidence": t.signal_confidence,
                "signal_action": t.signal_action,
                "created_at": t.created_at.isoformat() if t.created_at else None,
                "filled_at": t.filled_at.isoformat() if t.filled_at else None,
                "closed_at": t.closed_at.isoformat() if t.closed_at else None,
                "status": t.status,
                "is_closed": t.is_closed,
            }
            for t in trades
        ]
    }


@router.get("/history")
async def trade_history(days: int = Query(default=7, ge=1, le=90)):
    """Trade history for past N days."""
    trade_log = get_trade_log()
    from datetime import datetime, timedelta
    from sqlmodel import select
    from backend.db.database import get_session
    from backend.db.models import Trade

    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    with get_session() as session:
        stmt = select(Trade).where(Trade.created_at >= datetime.strptime(cutoff, "%Y-%m-%d")).order_by(Trade.created_at.desc())
        trades = session.exec(stmt).all()

    return {
        "days": days,
        "total": len(trades),
        "trades": [
            {
                "id": t.id,
                "symbol": t.symbol,
                "transaction_type": t.transaction_type,
                "quantity": t.quantity,
                "price": t.price,
                "average_price": t.average_price,
                "realized_pnl": t.realized_pnl,
                "status": t.status,
            }
            for t in trades
        ],
    }


@router.get("/performance")
async def daily_performance(days: int = Query(default=30, ge=1, le=365)):
    """Daily performance aggregates."""
    from datetime import datetime, timedelta
    from sqlmodel import select
    from backend.db.database import get_session
    from backend.db.models import DailyPerformance

    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    with get_session() as session:
        stmt = (
            select(DailyPerformance)
            .where(DailyPerformance.date >= cutoff)
            .order_by(DailyPerformance.date.desc())
        )
        rows = session.exec(stmt).all()

    return {
        "days": days,
        "records": [
            {
                "date": r.date,
                "total_trades": r.total_trades,
                "winning_trades": r.winning_trades,
                "losing_trades": r.losing_trades,
                "gross_pnl": r.gross_pnl,
                "net_pnl": r.net_pnl,
                "total_charges": r.total_charges,
                "win_rate": r.win_rate,
                "avg_win": r.avg_win,
                "avg_loss": r.avg_loss,
            }
            for r in rows
        ],
    }


@router.get("/patterns")
async def pattern_stats():
    """Pattern win-rate stats from experience DB."""
    trade_log = get_trade_log()
    return {"patterns": trade_log.get_pattern_stats()}
