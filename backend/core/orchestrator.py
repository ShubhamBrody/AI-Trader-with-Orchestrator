"""Orchestrator — Central coordinator for all trading agents and market hours lifecycle."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time as dtime
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from backend.agents.base import AgentStatus
from backend.agents.market_analyst import MarketAnalystAgent
from backend.agents.risk_manager import RiskManagerAgent
from backend.agents.scout import ScoutAgent
from backend.agents.trade_executor import TradeExecutorAgent
from backend.core.config import get_config
from backend.core.events import get_event_bus, CH_DASHBOARD, CH_AGENT_STATUS
from backend.db.database import init_db
from backend.db.models import DailyPerformance
from backend.db.trade_log import get_trade_log
from backend.upstox.market_data import get_market_data_manager

logger = logging.getLogger(__name__)

# IST market hours
MARKET_OPEN = dtime(9, 15)
MARKET_CLOSE = dtime(15, 30)
PRE_MARKET_SCAN = dtime(8, 30)
SQUAREOFF_TIME = dtime(15, 15)


class Orchestrator:
    """Central coordinator that manages agent lifecycle and market-hours scheduling.

    Workflow:
    1. 08:30 — Scout scans and picks top 5 stocks
    2. 09:15 — Market opens, start WebSocket, activate Analyst + Executor
    3. 09:15-15:15 — Continuous loop: Analyst → Risk Manager → Executor
    4. 15:15 — Auto-squareoff all intraday positions
    5. 15:30 — Market close, generate daily report, stop all agents
    """

    def __init__(self) -> None:
        self.scout = ScoutAgent()
        self.analyst = MarketAnalystAgent()
        self.executor = TradeExecutorAgent()
        self.risk_manager = RiskManagerAgent()

        self._scheduler = AsyncIOScheduler()
        self._analysis_task: asyncio.Task | None = None
        self._risk_task: asyncio.Task | None = None
        self._running = False
        self._market_active = False

    async def start(self) -> None:
        """Initialize everything and start the orchestrator."""
        logger.info("=" * 60)
        logger.info("AI TRADER ORCHESTRATOR STARTING")
        logger.info("Mode: %s", get_config().mode.upper())
        logger.info("=" * 60)

        # Initialize database
        init_db()

        # Connect event bus
        event_bus = get_event_bus()
        try:
            await event_bus.connect()
        except Exception:
            logger.warning("Redis not available — events will be local only")

        # Start all agents
        await self.scout.start()
        await self.analyst.start()
        await self.executor.start()
        await self.risk_manager.start()

        # Set up event bus listeners
        try:
            await event_bus.start_listening()
        except Exception:
            logger.warning("EventBus listening failed — continuing without pub/sub")

        # Schedule daily jobs
        self._scheduler.add_job(
            self._pre_market_scan, "cron",
            hour=8, minute=30, id="pre_market_scan",
            misfire_grace_time=300,
        )
        self._scheduler.add_job(
            self._market_open, "cron",
            hour=9, minute=15, id="market_open",
            misfire_grace_time=60,
        )
        self._scheduler.add_job(
            self._squareoff, "cron",
            hour=15, minute=15, id="squareoff",
            misfire_grace_time=60,
        )
        self._scheduler.add_job(
            self._market_close, "cron",
            hour=15, minute=30, id="market_close",
            misfire_grace_time=300,
        )
        self._scheduler.start()

        self._running = True
        logger.info("Orchestrator started — scheduled jobs active")

        # If we're starting during market hours, catch up
        await self._check_and_catchup()

    async def stop(self) -> None:
        """Gracefully stop everything."""
        logger.info("Orchestrator stopping...")
        self._running = False

        # Cancel ongoing tasks
        if self._analysis_task and not self._analysis_task.done():
            self._analysis_task.cancel()
        if self._risk_task and not self._risk_task.done():
            self._risk_task.cancel()

        # Stop agents
        await self.scout.stop()
        await self.analyst.stop()
        await self.executor.stop()
        await self.risk_manager.stop()

        # Disconnect market data
        get_market_data_manager().disconnect()

        # Stop scheduler
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

        # Disconnect event bus
        try:
            await get_event_bus().disconnect()
        except Exception:
            pass

        logger.info("Orchestrator stopped")

    # ── Scheduled Jobs ─────────────────────────────────────

    async def _pre_market_scan(self) -> None:
        """08:30 — Run Scout agent for stock selection."""
        logger.info("=== PRE-MARKET SCAN ===")
        try:
            picks = await self.scout.run_cycle()
            if picks:
                inst_keys = self.scout.get_instrument_keys()
                self.analyst.set_instruments(inst_keys)
                logger.info("Scout selected %d stocks, Analyst configured", len(picks))
            else:
                logger.warning("Scout returned no picks")

            await self._publish_status()
        except Exception:
            logger.exception("Pre-market scan failed")

    async def _market_open(self) -> None:
        """09:15 — Market opens, start live data and analysis loop."""
        logger.info("=== MARKET OPEN ===")
        self._market_active = True

        # Subscribe to live market data
        inst_keys = self.scout.get_instrument_keys()
        if not inst_keys:
            logger.warning("No instruments to track — Scout may not have run")
            return

        mdm = get_market_data_manager()
        mdm.connect(inst_keys, mode="full")

        # Start the continuous analysis loop
        self._analysis_task = asyncio.create_task(self._analysis_loop())
        self._risk_task = asyncio.create_task(self._risk_tracking_loop())

        await self._publish_status()

    async def _squareoff(self) -> None:
        """15:15 — Square off all intraday positions."""
        logger.info("=== SQUAREOFF TIME ===")
        self._market_active = False

        # Cancel analysis loop
        if self._analysis_task and not self._analysis_task.done():
            self._analysis_task.cancel()

        # Square off all positions
        await self.executor.squareoff_all()
        await self._publish_status()

    async def _market_close(self) -> None:
        """15:30 — Market closed, generate daily report."""
        logger.info("=== MARKET CLOSE ===")
        self._market_active = False

        # Stop market data
        get_market_data_manager().disconnect()

        # Cancel risk tracking
        if self._risk_task and not self._risk_task.done():
            self._risk_task.cancel()

        # Generate daily performance record
        await self._generate_daily_report()
        await self._publish_status()

    # ── Continuous Loops ───────────────────────────────────

    async def _analysis_loop(self) -> None:
        """Continuous loop: analyze candles every N seconds during market hours."""
        cfg = get_config()
        interval = cfg.analyst.candle_interval_sec

        try:
            while self._running and self._market_active:
                try:
                    signals = await self.analyst.run_cycle()
                    if signals:
                        logger.info("Analyst produced %d actionable signals", len(signals))
                    await self.executor.run_cycle()
                    await self.executor.check_trailing_stops()
                except Exception:
                    logger.exception("Analysis loop error")

                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            logger.info("Analysis loop cancelled")

    async def _risk_tracking_loop(self) -> None:
        """Continuous loop: track P&L and risk metrics."""
        try:
            while self._running and self._market_active:
                try:
                    await self.risk_manager.run_cycle()

                    if self.risk_manager.is_halted:
                        logger.warning("Risk Manager halted trading — stopping analysis")
                        if self._analysis_task and not self._analysis_task.done():
                            self._analysis_task.cancel()
                        break
                except Exception:
                    logger.exception("Risk tracking error")

                await asyncio.sleep(30)  # Check every 30 sec
        except asyncio.CancelledError:
            logger.info("Risk tracking loop cancelled")

    # ── Catch-up Logic ─────────────────────────────────────

    async def _check_and_catchup(self) -> None:
        """If starting mid-day, catch up to current market state."""
        now = datetime.now().time()

        if now >= PRE_MARKET_SCAN and not self.scout.picks:
            logger.info("Catching up: running pre-market scan")
            await self._pre_market_scan()

        if MARKET_OPEN <= now < SQUAREOFF_TIME and not self._market_active:
            logger.info("Catching up: market is open, starting live data")
            await self._market_open()

    # ── Manual Controls ────────────────────────────────────

    async def trigger_scan(self, on_progress=None) -> list[dict]:
        """Manual trigger for stock scanning."""
        return await self.scout.run_cycle(on_progress=on_progress)

    async def emergency_stop(self) -> None:
        """Emergency: stop all trading and close positions."""
        logger.warning("!!! EMERGENCY STOP TRIGGERED !!!")
        self._market_active = False

        if self._analysis_task and not self._analysis_task.done():
            self._analysis_task.cancel()
        if self._risk_task and not self._risk_task.done():
            self._risk_task.cancel()

        await self.executor.squareoff_all()
        get_market_data_manager().disconnect()

        event_bus = get_event_bus()
        await event_bus.publish(CH_DASHBOARD, {
            "type": "emergency_stop",
            "timestamp": datetime.now().isoformat(),
        })

    async def resume_trading(self) -> None:
        """Resume after emergency stop or risk halt."""
        self.risk_manager.reset_halt()
        if self.scout.picks and MARKET_OPEN <= datetime.now().time() < SQUAREOFF_TIME:
            self._market_active = True
            self._analysis_task = asyncio.create_task(self._analysis_loop())
            self._risk_task = asyncio.create_task(self._risk_tracking_loop())
            logger.info("Trading resumed")

    # ── Reporting ──────────────────────────────────────────

    async def _generate_daily_report(self) -> None:
        """Generate end-of-day performance record."""
        trade_log = get_trade_log()
        trades = trade_log.get_today_trades()
        today = datetime.now().strftime("%Y-%m-%d")

        closed_trades = [t for t in trades if t.is_closed]
        wins = [t for t in closed_trades if t.realized_pnl > 0]
        losses = [t for t in closed_trades if t.realized_pnl < 0]

        gross_pnl = sum(t.realized_pnl for t in closed_trades)
        total_charges = sum(t.actual_charges or t.estimated_charges for t in trades)
        net_pnl = gross_pnl - total_charges

        cfg = get_config()
        perf = DailyPerformance(
            date=today,
            total_trades=len(trades),
            winning_trades=len(wins),
            losing_trades=len(losses),
            gross_pnl=gross_pnl,
            total_charges=total_charges,
            net_pnl=net_pnl,
            capital_start=cfg.trading.capital,
            capital_end=cfg.trading.capital + net_pnl,
            win_rate=(len(wins) / len(closed_trades) * 100) if closed_trades else 0,
            avg_win=(sum(t.realized_pnl for t in wins) / len(wins)) if wins else 0,
            avg_loss=(sum(t.realized_pnl for t in losses) / len(losses)) if losses else 0,
            best_trade_pnl=max((t.realized_pnl for t in closed_trades), default=0),
            worst_trade_pnl=min((t.realized_pnl for t in closed_trades), default=0),
            stocks_traded=",".join(set(t.symbol for t in trades)),
        )
        trade_log.save_daily_performance(perf)
        logger.info("Daily report: P&L=₹%.2f, Win Rate=%.0f%%, Trades=%d",
                     net_pnl, perf.win_rate, len(trades))

    async def _publish_status(self) -> None:
        """Publish all agent statuses to dashboard."""
        try:
            event_bus = get_event_bus()
            await event_bus.publish(CH_AGENT_STATUS, {
                "agents": {
                    "scout": self.scout.get_status(),
                    "analyst": self.analyst.get_status(),
                    "executor": self.executor.get_status(),
                    "risk_manager": self.risk_manager.get_status(),
                },
                "market_active": self._market_active,
                "mode": get_config().mode,
                "timestamp": datetime.now().isoformat(),
            })
        except Exception:
            pass

    def get_full_status(self) -> dict[str, Any]:
        """Get complete system state for the dashboard."""
        return {
            "mode": get_config().mode,
            "market_active": self._market_active,
            "agents": {
                "scout": self.scout.get_status(),
                "analyst": self.analyst.get_status(),
                "executor": self.executor.get_status(),
                "risk_manager": self.risk_manager.get_status(),
            },
            "picks": self.scout.picks,
            "signals": self.analyst.get_all_signals(),
            "active_orders": self.executor.get_active_orders(),
            "risk_halted": self.risk_manager.is_halted,
            "timestamp": datetime.now().isoformat(),
        }


# Singleton
_orchestrator: Orchestrator | None = None


def get_orchestrator() -> Orchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = Orchestrator()
    return _orchestrator
