"""Upstox portfolio wrapper — holdings, positions, fund & margin."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import upstox_client
from upstox_client.rest import ApiException

from backend.upstox.auth import get_upstox_auth

logger = logging.getLogger(__name__)


def _is_auth_error(exc: Exception) -> bool:
    """Check if the exception is a 401 Unauthorized from Upstox."""
    return isinstance(exc, ApiException) and exc.status == 401


@dataclass
class Position:
    instrument_token: str
    quantity: int
    average_price: float
    last_price: float
    pnl: float
    product: str  # I = intraday, D = delivery
    exchange: str
    trading_symbol: str

    @property
    def is_open(self) -> bool:
        return self.quantity != 0

    @property
    def market_value(self) -> float:
        return abs(self.quantity) * self.last_price

    @property
    def side(self) -> str:
        return "LONG" if self.quantity > 0 else "SHORT" if self.quantity < 0 else "FLAT"


@dataclass
class Holding:
    instrument_token: str
    quantity: int
    average_price: float
    last_price: float
    pnl: float
    trading_symbol: str
    isin: str


@dataclass
class FundMargin:
    available_margin: float
    used_margin: float
    total_balance: float
    payin_amount: float


class PortfolioClient:
    """Wrapper around Upstox PortfolioApi and UserApi."""

    def get_positions(self) -> list[Position]:
        """Get all current-day positions."""
        auth = get_upstox_auth()
        api = upstox_client.PortfolioApi(auth.get_api_client())
        try:
            resp = api.get_positions(api_version="2.0")
            if not resp.data:
                return []
            positions = []
            for p in resp.data:
                positions.append(Position(
                    instrument_token=getattr(p, "instrument_token", ""),
                    quantity=getattr(p, "quantity", 0),
                    average_price=getattr(p, "average_price", 0.0),
                    last_price=getattr(p, "last_price", 0.0),
                    pnl=getattr(p, "pnl", 0.0),
                    product=getattr(p, "product", ""),
                    exchange=getattr(p, "exchange", ""),
                    trading_symbol=getattr(p, "trading_symbol", ""),
                ))
            return positions
        except Exception as exc:
            if _is_auth_error(exc):
                logger.warning("Positions: token rejected by Upstox (401). Please re-authenticate.")
            else:
                logger.exception("Failed to fetch positions")
            return []

    def get_holdings(self) -> list[Holding]:
        """Get all long-term holdings."""
        auth = get_upstox_auth()
        api = upstox_client.PortfolioApi(auth.get_api_client())
        try:
            resp = api.get_holdings(api_version="2.0")
            if not resp.data:
                return []
            holdings = []
            for h in resp.data:
                holdings.append(Holding(
                    instrument_token=getattr(h, "instrument_token", ""),
                    quantity=getattr(h, "quantity", 0),
                    average_price=getattr(h, "average_price", 0.0),
                    last_price=getattr(h, "last_price", 0.0),
                    pnl=getattr(h, "pnl", 0.0),
                    trading_symbol=getattr(h, "trading_symbol", ""),
                    isin=getattr(h, "isin", ""),
                ))
            return holdings
        except Exception as exc:
            if _is_auth_error(exc):
                logger.warning("Holdings: token rejected by Upstox (401). Please re-authenticate.")
            else:
                logger.exception("Failed to fetch holdings")
            return []

    def get_fund_margin(self) -> FundMargin:
        """Get available funds and margin."""
        auth = get_upstox_auth()
        api = upstox_client.UserApi(auth.get_api_client())
        try:
            resp = api.get_user_fund_margin(api_version="2.0")
            data = resp.data if resp.data else {}
            # Upstox returns equity and commodity segments
            equity = getattr(data, "equity", None) or {}
            available = float(getattr(equity, "available_margin", 0) if hasattr(equity, "available_margin") else equity.get("available_margin", 0))
            used = float(getattr(equity, "used_margin", 0) if hasattr(equity, "used_margin") else equity.get("used_margin", 0))
            payin = float(getattr(equity, "payin_amount", 0) if hasattr(equity, "payin_amount") else equity.get("payin_amount", 0))
            return FundMargin(
                available_margin=available,
                used_margin=used,
                total_balance=available + used,
                payin_amount=payin,
            )
        except Exception as exc:
            if _is_auth_error(exc):
                logger.warning("Fund margin: token rejected by Upstox (401). Please re-authenticate.")
            else:
                logger.exception("Failed to fetch fund margin")
            return FundMargin(0, 0, 0, 0)

    def get_user_profile(self) -> dict[str, Any]:
        """Get user profile info."""
        auth = get_upstox_auth()
        api = upstox_client.UserApi(auth.get_api_client())
        try:
            resp = api.get_profile(api_version="2.0")
            return resp.data if resp.data else {}
        except Exception as exc:
            if _is_auth_error(exc):
                logger.warning("User profile: token rejected by Upstox (401). Please re-authenticate.")
            else:
                logger.exception("Failed to fetch user profile")
            return {}

    def get_open_positions_pnl(self) -> float:
        """Sum P&L of all open positions."""
        return sum(p.pnl for p in self.get_positions() if p.is_open)


_portfolio: PortfolioClient | None = None


def get_portfolio_client() -> PortfolioClient:
    global _portfolio
    if _portfolio is None:
        _portfolio = PortfolioClient()
    return _portfolio
