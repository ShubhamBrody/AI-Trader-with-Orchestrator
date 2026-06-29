"""End-to-end API tests — full HTTP round-trips through FastAPI.

Covers: settings, agents, trades, and cross-cutting concerns like CORS.
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import patch, MagicMock, AsyncMock

import pytest


# ── Settings routes E2E ───────────────────────────────────


class TestSettingsE2E:
    def test_get_settings(self, client, patch_auth):
        resp = client.get("/api/settings/")
        assert resp.status_code == 200
        data = resp.json()
        assert data["mode"] == "sandbox"
        assert "trading" in data
        assert "risk" in data
        assert data["trading"]["capital"] == 100_000

    def test_patch_trading_settings(self, client, patch_auth):
        resp = client.patch(
            "/api/settings/trading",
            json={"capital": 200_000, "max_positions": 3},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

        # Verify the change took effect
        resp2 = client.get("/api/settings/")
        assert resp2.json()["trading"]["capital"] == 200_000
        assert resp2.json()["trading"]["max_positions"] == 3

    def test_patch_risk_settings(self, client, patch_auth):
        resp = client.patch(
            "/api/settings/trading",
            json={"initial_confidence_threshold": 0.9, "min_risk_reward": 2.0},
        )
        assert resp.status_code == 200

    def test_patch_empty_body(self, client, patch_auth):
        resp = client.patch("/api/settings/trading", json={})
        assert resp.status_code == 200


# ── Agent routes E2E ──────────────────────────────────────


class TestAgentRoutesE2E:
    def test_agent_status(self, client, patch_auth):
        resp = client.get("/api/agents/status")
        assert resp.status_code == 200
        data = resp.json()
        # Orchestrator's get_full_status returns agent statuses
        assert isinstance(data, dict)

    def test_trigger_scan(self, client, patch_auth):
        with patch("backend.core.orchestrator.Orchestrator.trigger_scan",
                    new_callable=AsyncMock, return_value=[]):
            resp = client.post("/api/agents/scan")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "picks" in data

    def test_emergency_stop(self, client, patch_auth):
        with patch("backend.core.orchestrator.Orchestrator.emergency_stop",
                    new_callable=AsyncMock):
            resp = client.post("/api/agents/emergency-stop")

        assert resp.status_code == 200
        assert "Emergency stop" in resp.json()["message"]

    def test_resume(self, client, patch_auth):
        with patch("backend.core.orchestrator.Orchestrator.resume_trading",
                    new_callable=AsyncMock):
            resp = client.post("/api/agents/resume")

        assert resp.status_code == 200
        assert "resumed" in resp.json()["message"].lower()


# ── Trade routes E2E ──────────────────────────────────────


class TestTradeRoutesE2E:
    def test_today_trades_empty(self, client, patch_auth):
        resp = client.get("/api/trades/today")
        assert resp.status_code == 200
        data = resp.json()
        assert data["trades"] == []

    def test_today_trades_with_data(self, client, patch_auth, patch_db):
        """Insert a trade into the test DB and verify it appears."""
        from backend.db.models import Trade
        from backend.db.database import get_session

        with get_session() as session:
            trade = Trade(
                order_id="ORD001",
                instrument_token="NSE_EQ|INE002A01018",
                symbol="RELIANCE",
                transaction_type="BUY",
                product="I",
                order_type="MARKET",
                quantity=10,
                price=2500.0,
                status="FILLED",
                signal_action="LONG",
                signal_confidence=0.85,
                created_at=datetime.now(),
            )
            session.add(trade)
            session.commit()

        resp = client.get("/api/trades/today")
        assert resp.status_code == 200
        trades = resp.json()["trades"]
        assert len(trades) == 1
        assert trades[0]["symbol"] == "RELIANCE"
        assert trades[0]["transaction_type"] == "BUY"
        assert trades[0]["quantity"] == 10

    def test_trade_history_default(self, client, patch_auth, patch_db):
        resp = client.get("/api/trades/history")
        assert resp.status_code == 200
        data = resp.json()
        assert data["days"] == 7
        assert data["total"] == 0
        assert data["trades"] == []

    def test_trade_history_custom_days(self, client, patch_auth, patch_db):
        resp = client.get("/api/trades/history?days=30")
        assert resp.status_code == 200
        assert resp.json()["days"] == 30

    def test_trade_history_invalid_days(self, client, patch_auth, patch_db):
        resp = client.get("/api/trades/history?days=0")
        assert resp.status_code == 422  # Validation error: ge=1

    def test_performance_empty(self, client, patch_auth, patch_db):
        resp = client.get("/api/trades/performance")
        assert resp.status_code == 200
        data = resp.json()
        assert data["records"] == []

    def test_pattern_stats_empty(self, client, patch_auth, patch_db):
        resp = client.get("/api/trades/patterns")
        assert resp.status_code == 200
        assert resp.json()["patterns"] == {}


# ── CORS E2E ──────────────────────────────────────────────


class TestCORS:
    def test_cors_allows_localhost_3000(self, client):
        resp = client.options(
            "/api/auth/status",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        # CORS middleware should respond
        assert resp.status_code in (200, 204)

    def test_cors_headers_present(self, client, patch_auth):
        resp = client.get(
            "/api/auth/status",
            headers={"Origin": "http://localhost:3000"},
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"


# ── Config unit tests ─────────────────────────────────────


class TestConfig:
    def test_app_config_defaults(self):
        from backend.core.config import AppConfig
        cfg = AppConfig()
        assert cfg.mode == "sandbox"
        assert cfg.is_sandbox is True
        assert cfg.trading.capital == 100_000
        assert cfg.risk.initial_confidence_threshold == 0.7

    def test_max_trade_amount(self):
        from backend.core.config import AppConfig
        cfg = AppConfig(trading={"capital": 100_000, "max_per_trade_pct": 20.0})
        assert cfg.max_trade_amount == 20_000.0

    def test_daily_loss_limit(self):
        from backend.core.config import AppConfig
        cfg = AppConfig(trading={"capital": 100_000, "daily_loss_limit_pct": 2.0})
        assert cfg.daily_loss_limit == 2_000.0

    def test_resolve_env_vars(self, monkeypatch):
        monkeypatch.setenv("TEST_KEY", "test_value")
        from backend.core.config import _resolve_env_vars
        result = _resolve_env_vars("${TEST_KEY}")
        assert result == "test_value"

    def test_resolve_env_vars_nested(self, monkeypatch):
        monkeypatch.setenv("NESTED_VAL", "hello")
        from backend.core.config import _resolve_env_vars
        result = _resolve_env_vars({"key": "${NESTED_VAL}", "list": ["${NESTED_VAL}"]})
        assert result == {"key": "hello", "list": ["hello"]}

    def test_reset_config(self):
        from backend.core.config import reset_config, get_config
        reset_config()
        cfg = get_config()
        assert cfg is not None
        reset_config()  # clean up


# ── Database & TradeLog unit tests ────────────────────────


class TestTradeLog:
    def test_log_and_retrieve_trade(self, patch_config, patch_db):
        from backend.db.trade_log import TradeLog
        from backend.db.models import Trade

        tl = TradeLog()
        trade = Trade(
            order_id="ORD100",
            instrument_token="NSE_EQ|INE002A01018",
            symbol="RELIANCE",
            transaction_type="BUY",
            product="I",
            order_type="MARKET",
            quantity=10,
            price=2500.0,
            status="FILLED",
            created_at=datetime.now(),
        )
        saved = tl.log_trade(trade)
        assert saved.id is not None

        today = tl.get_today_trades()
        assert len(today) == 1
        assert today[0].symbol == "RELIANCE"

    def test_today_pnl_empty(self, patch_config, patch_db):
        from backend.db.trade_log import TradeLog
        tl = TradeLog()
        assert tl.get_today_pnl() == 0.0

    def test_today_charges_empty(self, patch_config, patch_db):
        from backend.db.trade_log import TradeLog
        tl = TradeLog()
        assert tl.get_today_charges() == 0.0

    def test_consecutive_losses(self, patch_config, patch_db):
        from backend.db.trade_log import TradeLog
        from backend.db.models import Trade

        tl = TradeLog()
        # Log 3 losing trades
        for i in range(3):
            tl.log_trade(Trade(
                order_id=f"LOSS{i}",
                instrument_token="T",
                transaction_type="BUY",
                product="I",
                order_type="MARKET",
                quantity=1,
                price=100.0,
                realized_pnl=-50.0,
                is_closed=True,
                created_at=datetime.now(),
            ))

        assert tl.get_consecutive_losses() == 3

    def test_consecutive_losses_broken_by_win(self, patch_config, patch_db):
        from backend.db.trade_log import TradeLog
        from backend.db.models import Trade
        from datetime import timedelta

        tl = TradeLog()
        now = datetime.now()

        # Older winning trade
        tl.log_trade(Trade(
            order_id="WIN1",
            instrument_token="T",
            transaction_type="BUY",
            product="I",
            order_type="MARKET",
            quantity=1,
            price=100.0,
            realized_pnl=200.0,
            is_closed=True,
            created_at=now - timedelta(minutes=30),
            closed_at=now - timedelta(minutes=30),
        ))
        # Recent losing trade
        tl.log_trade(Trade(
            order_id="LOSS1",
            instrument_token="T",
            transaction_type="BUY",
            product="I",
            order_type="MARKET",
            quantity=1,
            price=100.0,
            realized_pnl=-50.0,
            is_closed=True,
            created_at=now,
            closed_at=now,
        ))

        assert tl.get_consecutive_losses() == 1

    def test_log_agent_decision(self, patch_config, patch_db):
        from backend.db.trade_log import TradeLog
        tl = TradeLog()
        # Should not raise
        tl.log_agent_decision(
            agent_name="scout",
            decision_type="STOCK_PICK",
            instrument_token="NSE_EQ|INE001",
            action="BUY",
            reasoning="High ATR",
        )

    def test_pattern_stats_empty(self, patch_config, patch_db):
        from backend.db.trade_log import TradeLog
        tl = TradeLog()
        stats = tl.get_pattern_stats()
        assert stats == {}

    def test_pattern_win_rate_insufficient_samples(self, patch_config, patch_db):
        from backend.db.trade_log import TradeLog
        tl = TradeLog()
        assert tl.get_pattern_win_rate("bullish_engulfing") is None


# ── DB Models unit tests ─────────────────────────────────


class TestModels:
    def test_trade_defaults(self):
        from backend.db.models import Trade
        t = Trade(
            order_id="O1",
            instrument_token="T1",
            transaction_type="BUY",
            product="I",
            order_type="MARKET",
            quantity=1,
            price=100.0,
        )
        assert t.status == "PENDING"
        assert t.is_closed is False
        assert t.realized_pnl == 0.0

    def test_daily_performance_defaults(self):
        from backend.db.models import DailyPerformance
        dp = DailyPerformance(date="2026-04-10")
        assert dp.total_trades == 0
        assert dp.net_pnl == 0.0

    def test_stock_pick_fields(self):
        from backend.db.models import StockPick
        pick = StockPick(
            date="2026-04-10",
            rank=1,
            symbol="RELIANCE",
            instrument_token="NSE_EQ|INE002A01018",
            reasoning="High ATR",
            screener_score=0.85,
            llm_score=0.9,
            final_score=0.875,
        )
        assert pick.symbol == "RELIANCE"
        assert pick.rank == 1
