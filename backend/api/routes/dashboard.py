"""Dashboard routes — portfolio, P&L, positions overview."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query

from backend.core.config import get_config
from backend.core.orchestrator import get_orchestrator
from backend.db.trade_log import get_trade_log
from backend.upstox.auth import get_upstox_auth
from backend.upstox.portfolio import PortfolioClient

router = APIRouter()


@router.get("/overview")
async def overview():
    """Full dashboard overview — system status, picks, positions, P&L.

    Capital and P&L come from real Upstox account when authenticated,
    falling back to config values otherwise.
    """
    orch = get_orchestrator()
    trade_log = get_trade_log()
    auth = get_upstox_auth()

    status = orch.get_full_status()
    today_trades = trade_log.get_today_trades()
    today_charges = trade_log.get_today_charges()

    # ── Real capital & P&L from Upstox ────────────────────
    capital = get_config().trading.capital  # fallback
    available_margin = 0.0
    used_margin = 0.0
    positions_pnl = 0.0

    if auth.is_authenticated:
        try:
            client = PortfolioClient()
            fm = client.get_fund_margin()
            if fm.total_balance > 0:
                capital = fm.total_balance
            available_margin = fm.available_margin
            used_margin = fm.used_margin

            # Real-time P&L from live positions
            positions_pnl = client.get_open_positions_pnl()
        except Exception:
            pass  # Fall back to config values

    # Combine: logged closed-trade P&L + live open-position P&L
    closed_pnl = trade_log.get_today_pnl()
    gross_pnl = closed_pnl + positions_pnl
    net_pnl = gross_pnl - today_charges

    # Market data streaming status
    from backend.upstox.market_data import get_market_data_manager
    mdm = get_market_data_manager()

    return {
        **status,
        "trades_today": len(today_trades),
        "gross_pnl": round(gross_pnl, 2),
        "total_charges": round(today_charges, 2),
        "net_pnl": round(net_pnl, 2),
        "positions_pnl": round(positions_pnl, 2),
        "closed_pnl": round(closed_pnl, 2),
        "capital": round(capital, 2),
        "available_margin": round(available_margin, 2),
        "used_margin": round(used_margin, 2),
        "market_data_connected": mdm._connected,
        "instruments_subscribed": len(mdm._subscribed_keys),
    }


@router.get("/positions")
async def positions():
    """Live positions from Upstox."""
    auth = get_upstox_auth()
    if not auth.is_authenticated:
        return {"error": "Not authenticated", "positions": []}

    client = PortfolioClient()
    pos_list = client.get_positions()
    return {
        "positions": [
            {
                "symbol": p.trading_symbol,
                "instrument_key": p.instrument_token,
                "quantity": p.quantity,
                "side": p.side,
                "avg_price": p.average_price,
                "ltp": p.last_price,
                "pnl": p.pnl,
                "market_value": p.market_value,
                "product": p.product,
            }
            for p in pos_list
        ]
    }


@router.get("/holdings")
async def holdings():
    """Holdings from Upstox demat."""
    auth = get_upstox_auth()
    if not auth.is_authenticated:
        return {"error": "Not authenticated", "holdings": []}

    client = PortfolioClient()
    h_list = client.get_holdings()
    return {
        "holdings": [
            {
                "symbol": h.trading_symbol,
                "isin": h.isin,
                "quantity": h.quantity,
                "avg_price": h.average_price,
                "ltp": h.last_price,
                "pnl": h.pnl,
            }
            for h in h_list
        ]
    }


@router.get("/funds")
async def funds():
    """Fund & margin details."""
    auth = get_upstox_auth()
    if not auth.is_authenticated:
        return {"error": "Not authenticated"}

    client = PortfolioClient()
    fm = client.get_fund_margin()
    if not fm:
        return {"error": "Could not fetch funds"}
    return {
        "available_margin": fm.available_margin,
        "used_margin": fm.used_margin,
        "payin_amount": fm.payin_amount,
        "total_balance": fm.total_balance,
    }


@router.get("/pnl")
async def pnl_summary():
    """Today's P&L breakdown."""
    trade_log = get_trade_log()
    trades = trade_log.get_today_trades()
    closed = [t for t in trades if t.is_closed]
    open_trades = [t for t in trades if not t.is_closed]

    gross = sum(t.realized_pnl for t in closed)
    charges = trade_log.get_today_charges()

    return {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "total_trades": len(trades),
        "closed_trades": len(closed),
        "open_trades": len(open_trades),
        "gross_pnl": gross,
        "total_charges": charges,
        "net_pnl": gross - charges,
        "winning": sum(1 for t in closed if t.realized_pnl > 0),
        "losing": sum(1 for t in closed if t.realized_pnl < 0),
    }


@router.get("/chart/{instrument_key:path}")
async def chart_data(instrument_key: str, n: int = Query(default=200, ge=10, le=500)):
    """Live candle data + active trade levels for charting.

    Returns OHLCV candles from the in-memory buffer plus SL/TP/entry
    markers for any active order on this instrument.
    """
    from backend.upstox.market_data import get_market_data_manager

    orch = get_orchestrator()
    mdm = get_market_data_manager()

    # Candle data
    candles = mdm.get_latest_candles(instrument_key, n)
    candle_list = [
        {
            "time": int(c.timestamp.timestamp()),
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
        }
        for c in candles
    ]

    # Latest tick for real-time LTP
    tick = mdm.get_latest_tick(instrument_key)
    ltp = tick.ltp if tick else (candle_list[-1]["close"] if candle_list else 0)

    # Active trade levels from executor
    active_orders = orch.executor.get_active_orders()
    levels: list[dict] = []
    for _oid, info in active_orders.items():
        if info.get("instrument_token") == instrument_key:
            if info.get("price"):
                levels.append({
                    "price": info["price"],
                    "label": "ENTRY",
                    "color": "#6366f1",
                    "side": info.get("action", ""),
                })
            if info.get("stop_loss"):
                levels.append({
                    "price": info["stop_loss"],
                    "label": "SL",
                    "color": "#ef4444",
                    "side": info.get("action", ""),
                })
            if info.get("target"):
                levels.append({
                    "price": info["target"],
                    "label": "TP",
                    "color": "#22c55e",
                    "side": info.get("action", ""),
                })

    # Latest signals for this instrument
    signal = orch.analyst.get_latest_signal(instrument_key)
    signal_dict = signal.to_dict() if signal else None

    return {
        "instrument_key": instrument_key,
        "candles": candle_list,
        "ltp": ltp,
        "levels": levels,
        "signal": signal_dict,
    }
