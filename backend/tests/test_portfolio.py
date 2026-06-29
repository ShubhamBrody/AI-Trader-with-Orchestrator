"""Unit tests for backend.upstox.portfolio — Position, Holding, FundMargin, PortfolioClient."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from backend.upstox.portfolio import Position, Holding, FundMargin, PortfolioClient


# ── Position dataclass tests ──────────────────────────────


class TestPosition:
    def test_long_position(self):
        p = Position(
            instrument_token="NSE_EQ|INE002A01018",
            quantity=10,
            average_price=2500.0,
            last_price=2550.0,
            pnl=500.0,
            product="I",
            exchange="NSE",
            trading_symbol="RELIANCE",
        )
        assert p.side == "LONG"
        assert p.is_open is True
        assert p.market_value == 25500.0

    def test_short_position(self):
        p = Position(
            instrument_token="NSE_EQ|INE467B01029",
            quantity=-5,
            average_price=1200.0,
            last_price=1180.0,
            pnl=100.0,
            product="I",
            exchange="NSE",
            trading_symbol="TATAMOTORS",
        )
        assert p.side == "SHORT"
        assert p.is_open is True
        assert p.market_value == 5900.0

    def test_flat_position(self):
        p = Position(
            instrument_token="NSE_EQ|INE001",
            quantity=0,
            average_price=100.0,
            last_price=100.0,
            pnl=0.0,
            product="I",
            exchange="NSE",
            trading_symbol="TEST",
        )
        assert p.side == "FLAT"
        assert p.is_open is False
        assert p.market_value == 0.0


# ── FundMargin dataclass tests ────────────────────────────


class TestFundMargin:
    def test_fund_margin_fields(self):
        fm = FundMargin(
            available_margin=85000.0,
            used_margin=15000.0,
            total_balance=100000.0,
            payin_amount=100000.0,
        )
        assert fm.available_margin == 85000.0
        assert fm.used_margin == 15000.0
        assert fm.total_balance == 100000.0

    def test_zero_fund_margin(self):
        fm = FundMargin(0, 0, 0, 0)
        assert fm.available_margin == 0.0


# ── PortfolioClient tests ─────────────────────────────────


class TestPortfolioClient:
    def test_get_positions_no_data(self, patch_auth):
        """Returns empty list when Upstox returns no data."""
        mock_api = MagicMock()
        mock_resp = MagicMock()
        mock_resp.data = None
        mock_api.get_positions.return_value = mock_resp

        with patch("upstox_client.PortfolioApi", return_value=mock_api):
            client = PortfolioClient()
            result = client.get_positions()

        assert result == []

    def test_get_positions_with_data(self, patch_auth):
        """Returns parsed Position list from Upstox API response."""
        mock_position = MagicMock()
        mock_position.instrument_token = "NSE_EQ|INE002A01018"
        mock_position.quantity = 10
        mock_position.average_price = 2500.0
        mock_position.last_price = 2550.0
        mock_position.pnl = 500.0
        mock_position.product = "I"
        mock_position.exchange = "NSE"
        mock_position.trading_symbol = "RELIANCE"

        mock_api = MagicMock()
        mock_resp = MagicMock()
        mock_resp.data = [mock_position]
        mock_api.get_positions.return_value = mock_resp

        with patch("upstox_client.PortfolioApi", return_value=mock_api):
            client = PortfolioClient()
            result = client.get_positions()

        assert len(result) == 1
        assert result[0].trading_symbol == "RELIANCE"
        assert result[0].quantity == 10

    def test_get_positions_api_error(self, patch_auth):
        """Returns empty list on API exception."""
        mock_api = MagicMock()
        mock_api.get_positions.side_effect = Exception("API error")

        with patch("upstox_client.PortfolioApi", return_value=mock_api):
            client = PortfolioClient()
            result = client.get_positions()

        assert result == []

    def test_get_holdings_no_data(self, patch_auth):
        mock_api = MagicMock()
        mock_resp = MagicMock()
        mock_resp.data = None
        mock_api.get_holdings.return_value = mock_resp

        with patch("upstox_client.PortfolioApi", return_value=mock_api):
            client = PortfolioClient()
            result = client.get_holdings()

        assert result == []

    def test_get_holdings_with_data(self, patch_auth):
        mock_holding = MagicMock()
        mock_holding.instrument_token = "NSE_EQ|INE009A01021"
        mock_holding.quantity = 50
        mock_holding.average_price = 3200.0
        mock_holding.last_price = 3400.0
        mock_holding.pnl = 10000.0
        mock_holding.trading_symbol = "INFY"
        mock_holding.isin = "INE009A01021"

        mock_api = MagicMock()
        mock_resp = MagicMock()
        mock_resp.data = [mock_holding]
        mock_api.get_holdings.return_value = mock_resp

        with patch("upstox_client.PortfolioApi", return_value=mock_api):
            client = PortfolioClient()
            result = client.get_holdings()

        assert len(result) == 1
        assert result[0].trading_symbol == "INFY"

    def test_get_fund_margin_api_error(self, patch_auth):
        mock_api = MagicMock()
        mock_api.get_user_fund_margin.side_effect = Exception("Network error")

        with patch("upstox_client.UserApi", return_value=mock_api):
            client = PortfolioClient()
            fm = client.get_fund_margin()

        assert fm.available_margin == 0.0
        assert fm.used_margin == 0.0

    def test_get_open_positions_pnl(self, patch_auth):
        """Sum of P&L from open positions only."""
        mock_p1 = MagicMock()
        mock_p1.instrument_token = "T1"
        mock_p1.quantity = 10
        mock_p1.average_price = 100.0
        mock_p1.last_price = 110.0
        mock_p1.pnl = 100.0
        mock_p1.product = "I"
        mock_p1.exchange = "NSE"
        mock_p1.trading_symbol = "A"

        mock_p2 = MagicMock()
        mock_p2.instrument_token = "T2"
        mock_p2.quantity = 0  # closed
        mock_p2.average_price = 200.0
        mock_p2.last_price = 200.0
        mock_p2.pnl = 50.0
        mock_p2.product = "I"
        mock_p2.exchange = "NSE"
        mock_p2.trading_symbol = "B"

        mock_api = MagicMock()
        mock_resp = MagicMock()
        mock_resp.data = [mock_p1, mock_p2]
        mock_api.get_positions.return_value = mock_resp

        with patch("upstox_client.PortfolioApi", return_value=mock_api):
            client = PortfolioClient()
            total_pnl = client.get_open_positions_pnl()

        assert total_pnl == 100.0  # Only p1 is open
