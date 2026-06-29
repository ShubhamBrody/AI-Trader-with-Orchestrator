"""Tests for sandbox-mode API restrictions.

Upstox sandbox mode does not support certain APIs (positions, holdings, funds,
historical data, orders). These tests verify that our wrappers handle the
'This API is not available in sandbox mode' ValueError gracefully — returning
safe defaults instead of propagating errors.
"""

from __future__ import annotations

from unittest.mock import patch, MagicMock, AsyncMock

import pytest

SANDBOX_ERROR = ValueError("This API is not available in sandbox mode.")


# ── Portfolio sandbox tests ───────────────────────────────


class TestPortfolioSandboxMode:
    """Portfolio APIs should return empty/default when sandbox rejects them."""

    def test_get_positions_sandbox_returns_empty(self, patch_auth):
        from backend.upstox.portfolio import PortfolioClient

        mock_api = MagicMock()
        mock_api.get_positions.side_effect = SANDBOX_ERROR

        with patch("upstox_client.PortfolioApi", return_value=mock_api):
            client = PortfolioClient()
            result = client.get_positions()

        assert result == []

    def test_get_holdings_sandbox_returns_empty(self, patch_auth):
        from backend.upstox.portfolio import PortfolioClient

        mock_api = MagicMock()
        mock_api.get_holdings.side_effect = SANDBOX_ERROR

        with patch("upstox_client.PortfolioApi", return_value=mock_api):
            client = PortfolioClient()
            result = client.get_holdings()

        assert result == []

    def test_get_fund_margin_sandbox_returns_zeros(self, patch_auth):
        from backend.upstox.portfolio import PortfolioClient, FundMargin

        mock_api = MagicMock()
        mock_api.get_user_fund_margin.side_effect = SANDBOX_ERROR

        with patch("upstox_client.UserApi", return_value=mock_api):
            client = PortfolioClient()
            fm = client.get_fund_margin()

        assert isinstance(fm, FundMargin)
        assert fm.available_margin == 0.0
        assert fm.used_margin == 0.0
        assert fm.total_balance == 0.0

    def test_get_user_profile_sandbox_returns_empty_dict(self, patch_auth):
        from backend.upstox.portfolio import PortfolioClient

        mock_api = MagicMock()
        mock_api.get_profile.side_effect = SANDBOX_ERROR

        with patch("upstox_client.UserApi", return_value=mock_api):
            client = PortfolioClient()
            result = client.get_user_profile()

        assert result == {}

    def test_open_positions_pnl_sandbox_returns_zero(self, patch_auth):
        from backend.upstox.portfolio import PortfolioClient

        mock_api = MagicMock()
        mock_api.get_positions.side_effect = SANDBOX_ERROR

        with patch("upstox_client.PortfolioApi", return_value=mock_api):
            client = PortfolioClient()
            pnl = client.get_open_positions_pnl()

        assert pnl == 0.0


# ── Dashboard routes in sandbox mode ─────────────────────


class TestDashboardSandboxMode:
    """Dashboard endpoints should return clean JSON even when Upstox rejects."""

    def test_positions_route_sandbox(self, client, patch_auth):
        with patch("backend.api.routes.dashboard.PortfolioClient") as MockPC:
            MockPC.return_value.get_positions.side_effect = SANDBOX_ERROR
            # The route uses its own try, but PortfolioClient already catches.
            # Simulate what PortfolioClient returns on error:
            MockPC.return_value.get_positions.return_value = []
            MockPC.return_value.get_positions.side_effect = None
            resp = client.get("/api/dashboard/positions")

        assert resp.status_code == 200
        assert resp.json()["positions"] == []

    def test_holdings_route_sandbox(self, client, patch_auth):
        with patch("backend.api.routes.dashboard.PortfolioClient") as MockPC:
            MockPC.return_value.get_holdings.return_value = []
            resp = client.get("/api/dashboard/holdings")

        assert resp.status_code == 200
        assert resp.json()["holdings"] == []

    def test_funds_route_sandbox(self, client, patch_auth):
        from backend.upstox.portfolio import FundMargin

        with patch("backend.api.routes.dashboard.PortfolioClient") as MockPC:
            MockPC.return_value.get_fund_margin.return_value = FundMargin(0, 0, 0, 0)
            resp = client.get("/api/dashboard/funds")

        assert resp.status_code == 200
        data = resp.json()
        assert data["available_margin"] == 0.0
        assert data["total_balance"] == 0.0


# ── Order client sandbox tests ────────────────────────────


class TestOrderClientSandboxMode:
    """Order APIs should return failure responses when sandbox rejects them."""

    @pytest.mark.asyncio
    async def test_place_order_sandbox(self, patch_auth):
        from backend.upstox.orders import (
            OrderClient, OrderRequest, TransactionType, OrderType, ProductType,
        )

        mock_api = MagicMock()
        mock_api.place_order.side_effect = SANDBOX_ERROR

        with patch("upstox_client.OrderApiV3", return_value=mock_api):
            oc = OrderClient()
            result = await oc.place_order(OrderRequest(
                instrument_token="NSE_EQ|INE002A01018",
                quantity=10,
                transaction_type=TransactionType.BUY,
                order_type=OrderType.MARKET,
                product=ProductType.INTRADAY,
            ))

        assert result.success is False
        assert "sandbox" in result.message.lower()

    @pytest.mark.asyncio
    async def test_modify_order_sandbox(self, patch_auth):
        from backend.upstox.orders import OrderClient, OrderType, Validity

        mock_api = MagicMock()
        mock_api.modify_order.side_effect = SANDBOX_ERROR

        with patch("upstox_client.OrderApiV3", return_value=mock_api):
            oc = OrderClient()
            result = await oc.modify_order(
                "ORDER123",
                quantity=5,
                price=100.0,
                order_type=OrderType.LIMIT,
                trigger_price=0.0,
                validity=Validity.DAY,
            )

        assert result.success is False
        assert "sandbox" in result.message.lower()

    @pytest.mark.asyncio
    async def test_cancel_order_sandbox(self, patch_auth):
        from backend.upstox.orders import OrderClient

        mock_api = MagicMock()
        mock_api.cancel_order.side_effect = SANDBOX_ERROR

        with patch("upstox_client.OrderApiV3", return_value=mock_api):
            oc = OrderClient()
            result = await oc.cancel_order("ORDER456")

        assert result.success is False
        assert "sandbox" in result.message.lower()

    @pytest.mark.asyncio
    async def test_exit_all_positions_sandbox(self, patch_auth):
        from backend.upstox.orders import OrderClient

        mock_api = MagicMock()
        mock_api.exit_positions.side_effect = SANDBOX_ERROR

        with patch("upstox_client.OrderApi", return_value=mock_api):
            oc = OrderClient()
            result = await oc.exit_all_positions()

        assert result.success is False
        assert "sandbox" in result.message.lower()

    def test_get_order_book_sandbox(self, patch_auth):
        from backend.upstox.orders import OrderClient

        mock_api = MagicMock()
        mock_api.get_order_book.side_effect = SANDBOX_ERROR

        with patch("upstox_client.OrderApi", return_value=mock_api):
            oc = OrderClient()
            result = oc.get_order_book()

        assert result == []

    def test_get_order_details_sandbox(self, patch_auth):
        from backend.upstox.orders import OrderClient

        mock_api = MagicMock()
        mock_api.get_order_details.side_effect = SANDBOX_ERROR

        with patch("upstox_client.OrderApi", return_value=mock_api):
            oc = OrderClient()
            result = oc.get_order_details("ORDER789")

        assert result is None


# ── Historical data sandbox tests ─────────────────────────


class TestHistoricalDataSandboxMode:
    """History APIs should return empty DataFrames when sandbox rejects them."""

    def test_historical_candles_sandbox(self, patch_auth):
        from backend.upstox.market_data import HistoricalDataClient

        mock_api = MagicMock()
        mock_api.get_historical_candle_data1.side_effect = SANDBOX_ERROR

        with patch("upstox_client.HistoryV3Api", return_value=mock_api):
            hdc = HistoricalDataClient()
            df = hdc.get_historical_candles(
                instrument_key="NSE_EQ|INE002A01018",
                interval="day",
                to_date="2026-04-10",
                from_date="2026-03-10",
            )

        assert df.empty
        assert list(df.columns) == ["timestamp", "open", "high", "low", "close", "volume", "oi"]

    def test_intraday_candles_sandbox(self, patch_auth):
        from backend.upstox.market_data import HistoricalDataClient

        mock_api = MagicMock()
        mock_api.get_intra_day_candle_data.side_effect = SANDBOX_ERROR

        with patch("upstox_client.HistoryV3Api", return_value=mock_api):
            hdc = HistoricalDataClient()
            df = hdc.get_intraday_candles(
                instrument_key="NSE_EQ|INE002A01018",
                interval="1minute",
            )

        assert df.empty


# ── Rate limiter unit tests ───────────────────────────────


class TestRateLimiter:
    """RateLimiter should allow bursts and throttle when at capacity."""

    @pytest.mark.asyncio
    async def test_acquire_under_limit(self):
        from backend.upstox.orders import RateLimiter

        rl = RateLimiter(per_second=10, per_minute=500)
        # Should not block for a single acquire
        await rl.acquire()
        assert len(rl._second_tokens) == 1
        assert len(rl._minute_tokens) == 1

    @pytest.mark.asyncio
    async def test_acquire_multiple(self):
        from backend.upstox.orders import RateLimiter

        rl = RateLimiter(per_second=10, per_minute=500)
        for _ in range(5):
            await rl.acquire()
        assert len(rl._second_tokens) == 5


# ── Order enums & dataclass tests ─────────────────────────


class TestOrderModels:
    def test_order_request_defaults(self):
        from backend.upstox.orders import OrderRequest, TransactionType, OrderType, ProductType

        req = OrderRequest(
            instrument_token="NSE_EQ|INE002A01018",
            quantity=10,
            transaction_type=TransactionType.BUY,
        )
        assert req.order_type == OrderType.LIMIT
        assert req.product == ProductType.INTRADAY
        assert req.price == 0.0
        assert req.is_amo is False

    def test_order_response_success(self):
        from backend.upstox.orders import OrderResponse

        resp = OrderResponse(success=True, order_id="ORD001")
        assert resp.success is True
        assert resp.message == ""

    def test_order_response_failure(self):
        from backend.upstox.orders import OrderResponse

        resp = OrderResponse(success=False, message="Insufficient funds")
        assert resp.success is False
        assert resp.order_id == ""

    def test_order_detail_fields(self):
        from backend.upstox.orders import OrderDetail

        od = OrderDetail(
            order_id="ORD123",
            status="FILLED",
            instrument_token="NSE_EQ|INE002A01018",
            quantity=10,
            filled_quantity=10,
            price=2500.0,
            average_price=2498.5,
            transaction_type="BUY",
            product="I",
            order_type="MARKET",
            trading_symbol="RELIANCE",
            exchange="NSE",
        )
        assert od.order_id == "ORD123"
        assert od.filled_quantity == 10

    def test_enum_values(self):
        from backend.upstox.orders import OrderType, ProductType, TransactionType, Validity

        assert OrderType.MARKET.value == "MARKET"
        assert OrderType.SL_M.value == "SL-M"
        assert ProductType.INTRADAY.value == "I"
        assert ProductType.DELIVERY.value == "D"
        assert TransactionType.BUY.value == "BUY"
        assert Validity.IOC.value == "IOC"


# ── Interval parsing tests ────────────────────────────────


class TestIntervalParsing:
    """HistoricalDataClient._parse_interval maps strings to (unit, int)."""

    def test_parse_1minute(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        assert hdc._parse_interval("1minute") == ("minutes", 1)

    def test_parse_30minute(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        assert hdc._parse_interval("30minute") == ("minutes", 30)

    def test_parse_day(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        assert hdc._parse_interval("day") == ("days", 1)

    def test_parse_week(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        assert hdc._parse_interval("week") == ("weeks", 1)

    def test_parse_month(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        assert hdc._parse_interval("month") == ("months", 1)

    def test_parse_5minute(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        assert hdc._parse_interval("5minute") == ("minutes", 5)

    def test_parse_15minute(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        assert hdc._parse_interval("15minute") == ("minutes", 15)

    def test_parse_60minute(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        assert hdc._parse_interval("60minute") == ("minutes", 60)

    def test_parse_hours(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        assert hdc._parse_interval("1hour") == ("hours", 1)
        assert hdc._parse_interval("4hour") == ("hours", 4)

    def test_parse_unknown_fallback(self):
        from backend.upstox.market_data import HistoricalDataClient

        hdc = HistoricalDataClient()
        unit, interval = hdc._parse_interval("unknown")
        assert unit == "unknown"
        assert interval == 1
