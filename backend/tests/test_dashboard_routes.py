"""Unit tests for the dashboard API routes."""

from __future__ import annotations

from unittest.mock import patch, MagicMock

import pytest

from backend.upstox.portfolio import Position, Holding, FundMargin


# ── /api/dashboard/positions ──────────────────────────────


class TestPositionsRoute:
    def test_positions_unauthenticated(self, client, patch_auth_unauthenticated):
        resp = client.get("/api/dashboard/positions")
        assert resp.status_code == 200
        data = resp.json()
        assert data["positions"] == []
        assert "error" in data

    def test_positions_authenticated_empty(self, client, patch_auth):
        with patch("backend.api.routes.dashboard.PortfolioClient") as MockPC:
            MockPC.return_value.get_positions.return_value = []
            resp = client.get("/api/dashboard/positions")

        assert resp.status_code == 200
        assert resp.json()["positions"] == []

    def test_positions_authenticated_with_data(self, client, patch_auth, sample_positions):
        with patch("backend.api.routes.dashboard.PortfolioClient") as MockPC:
            MockPC.return_value.get_positions.return_value = sample_positions
            resp = client.get("/api/dashboard/positions")

        assert resp.status_code == 200
        positions = resp.json()["positions"]
        assert len(positions) == 2
        assert positions[0]["symbol"] == "RELIANCE"
        assert positions[0]["instrument_key"] == "NSE_EQ|INE002A01018"
        assert positions[0]["side"] == "LONG"
        assert positions[0]["market_value"] == 25500.0
        assert positions[1]["side"] == "SHORT"


# ── /api/dashboard/holdings ───────────────────────────────


class TestHoldingsRoute:
    def test_holdings_unauthenticated(self, client, patch_auth_unauthenticated):
        resp = client.get("/api/dashboard/holdings")
        assert resp.status_code == 200
        assert resp.json()["holdings"] == []

    def test_holdings_authenticated(self, client, patch_auth, sample_holdings):
        with patch("backend.api.routes.dashboard.PortfolioClient") as MockPC:
            MockPC.return_value.get_holdings.return_value = sample_holdings
            resp = client.get("/api/dashboard/holdings")

        assert resp.status_code == 200
        holdings = resp.json()["holdings"]
        assert len(holdings) == 1
        assert holdings[0]["symbol"] == "INFY"
        assert holdings[0]["isin"] == "INE009A01021"


# ── /api/dashboard/funds ──────────────────────────────────


class TestFundsRoute:
    def test_funds_unauthenticated(self, client, patch_auth_unauthenticated):
        resp = client.get("/api/dashboard/funds")
        assert resp.status_code == 200
        assert "error" in resp.json()

    def test_funds_authenticated(self, client, patch_auth, sample_fund_margin):
        with patch("backend.api.routes.dashboard.PortfolioClient") as MockPC:
            MockPC.return_value.get_fund_margin.return_value = sample_fund_margin
            resp = client.get("/api/dashboard/funds")

        assert resp.status_code == 200
        data = resp.json()
        assert data["available_margin"] == 85000.0
        assert data["used_margin"] == 15000.0
        assert data["total_balance"] == 100000.0


# ── /api/dashboard/overview ───────────────────────────────


class TestOverviewRoute:
    def test_overview_returns_status(self, client, patch_auth):
        resp = client.get("/api/dashboard/overview")
        assert resp.status_code == 200
        data = resp.json()
        assert "capital" in data
        assert "trades_today" in data
        assert "gross_pnl" in data
        assert "net_pnl" in data


# ── /api/dashboard/pnl ────────────────────────────────────


class TestPnlRoute:
    def test_pnl_empty(self, client, patch_auth):
        resp = client.get("/api/dashboard/pnl")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_trades"] == 0
        assert data["gross_pnl"] == 0
        assert data["net_pnl"] == 0
        assert data["winning"] == 0
        assert data["losing"] == 0
