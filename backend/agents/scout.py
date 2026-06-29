"""Agent 1: Scout — Daily stock picker using screener data + cloud LLM."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Callable, Awaitable

from backend.agents.base import BaseAgent
from backend.analysis.screener import StockScreener
from backend.core.config import get_config
from backend.core.events import get_event_bus, CH_AGENT_STATUS, CH_DASHBOARD
from backend.db.models import StockPick
from backend.db.trade_log import get_trade_log
from backend.llm.github_models_client import get_github_models_client
from backend.llm.prompts import SCOUT_SYSTEM, SCOUT_USER_TEMPLATE

logger = logging.getLogger(__name__)


class ScoutAgent(BaseAgent):
    """Selects top N stocks for today's intraday trading.

    Runs once daily before market open. Uses:
    1. Quantitative screener (ATR, RSI, volume, gaps)
    2. Cloud LLM (GitHub Models) for qualitative analysis
    """

    def __init__(self) -> None:
        super().__init__("scout")
        self._screener = StockScreener()
        self._picks: list[dict] = []

    async def start(self) -> None:
        self._set_running("Initialized")
        self.logger.info("Scout agent started")

    async def stop(self) -> None:
        self._set_idle()

    async def run_cycle(
        self,
        on_progress: Callable[[str], Awaitable[None]] | None = None,
    ) -> list[dict]:
        """Execute the stock selection process.

        Args:
            on_progress: Optional async callback invoked with human-readable
                         status strings as the scan progresses.
        """
        async def _emit(msg: str) -> None:
            if on_progress:
                await on_progress(msg)

        self._set_running("Screening stocks")
        cfg = get_config()
        trade_log = get_trade_log()

        try:
            # Step 1: Quantitative screening
            await _emit("Starting quantitative screener — scanning NIFTY50 and BANKNIFTY universe")
            screener_results = self._screener.screen_universe(
                sectors=cfg.scout.sectors,
                top_n=cfg.scout.num_stocks * 3,  # Get 3x for LLM to refine
            )

            if not screener_results:
                await _emit("Screener returned no results — markets may be closed or data unavailable")
                self.logger.warning("Screener returned no results")
                self._set_idle()
                return []

            await _emit(
                f"Screener found {len(screener_results)} candidates passing liquidity "
                f"(≥1M vol) & volatility (≥1.5% ATR) hard filters"
            )

            screener_data = "\n".join(
                f"{i+1}. {r.symbol} ({r.instrument_token}): "
                f"ATR%={r.atr_pct:.1f}, RSI={r.rsi_daily:.0f}, "
                f"AvgVol={r.avg_volume_20d:.0f}, Gap={r.gap_pct:+.1f}%, "
                f"RelStr={r.relative_strength:+.3f}, "
                f"Score={r.score:.3f}, "
                f"{'CATALYST ' if r.passed_catalyst else ''}"
                f"{'Near 52W High' if r.near_52w_high else ''}"
                f"{'Near 52W Low' if r.near_52w_low else ''}"
                for i, r in enumerate(screener_results)
            )

            # Step 2: LLM refinement
            self._set_running("LLM analysis")
            llm = get_github_models_client()

            if llm.is_available():
                await _emit("Sending candidates to AI model for qualitative analysis and ranking")
                user_prompt = SCOUT_USER_TEMPLATE.format(
                    date=datetime.now().strftime("%Y-%m-%d"),
                    market_context="Normal trading day",
                    screener_data=screener_data,
                    nifty_trend="Awaiting market open",
                    banknifty_trend="Awaiting market open",
                    global_cues="Check global markets",
                    num_stocks=cfg.scout.num_stocks,
                )
                llm_response = llm.chat_json(SCOUT_SYSTEM, user_prompt)
                llm_picks = llm_response.get("picks", [])
                await _emit(f"AI model returned {len(llm_picks)} refined picks with conviction scores")
            else:
                # Fallback: use screener results directly
                self.logger.warning("GitHub Models not available, using screener results only")
                llm_picks = [
                    {
                        "rank": i + 1,
                        "symbol": r.symbol,
                        "instrument_token": r.instrument_token,
                        "direction": "LONG" if r.rsi_daily < 50 else "SHORT",
                        "reasoning": f"Screener score: {r.score:.3f}",
                        "conviction": r.score,
                    }
                    for i, r in enumerate(screener_results[:cfg.scout.num_stocks])
                ]

            # Step 3: Save picks to database
            self._picks = llm_picks[:cfg.scout.num_stocks]
            symbols = [p.get("symbol", "?") for p in self._picks]
            await _emit(
                f"Selected top {len(self._picks)} stocks: {', '.join(symbols)} — saving to database"
            )
            today = datetime.now().strftime("%Y-%m-%d")

            for pick in self._picks:
                trade_log.save_stock_pick(StockPick(
                    date=today,
                    rank=pick.get("rank", 0),
                    symbol=pick.get("symbol", ""),
                    instrument_token=pick.get("instrument_token", ""),
                    reasoning=pick.get("reasoning", ""),
                    screener_score=next(
                        (r.score for r in screener_results if r.symbol == pick.get("symbol")), 0
                    ),
                    llm_score=pick.get("conviction", 0),
                    final_score=pick.get("conviction", 0),
                ))

                trade_log.log_agent_decision(
                    agent_name=self.name,
                    decision_type="STOCK_PICK",
                    instrument_token=pick.get("instrument_token", ""),
                    action=pick.get("direction", ""),
                    reasoning=pick.get("reasoning", ""),
                    data_snapshot=json.dumps(pick, default=str),
                )

            # Publish to event bus
            event_bus = get_event_bus()
            await event_bus.publish(CH_DASHBOARD, {
                "type": "stock_picks",
                "picks": self._picks,
                "timestamp": datetime.now().isoformat(),
            })
            await event_bus.publish(CH_AGENT_STATUS, {
                "agent": self.name,
                "status": "completed",
                "picks_count": len(self._picks),
            })

            self.logger.info("Scout selected %d stocks: %s", len(self._picks),
                             [p.get("symbol") for p in self._picks])
            await _emit("Scan complete — picks are ready")
            self._set_idle()
            return self._picks

        except Exception as e:
            self._set_error(str(e))
            await _emit(f"Scan failed: {e}")
            self.logger.exception("Scout agent failed")
            return []

    @property
    def picks(self) -> list[dict]:
        return self._picks

    def get_instrument_keys(self) -> list[str]:
        """Get instrument tokens of today's picks for WebSocket subscription."""
        return [p.get("instrument_token", "") for p in self._picks if p.get("instrument_token")]
