"""Agent 2: Market Analyst — Real-time candle analysis and signal generation."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from typing import Any

from backend.agents.base import BaseAgent
from backend.analysis.signals import SignalGenerator, TradingSignal, SignalAction
from backend.core.config import get_config
from backend.core.events import get_event_bus, CH_SIGNALS, CH_AGENT_STATUS, CH_DASHBOARD
from backend.db.trade_log import get_trade_log
from backend.llm.ollama_client import get_ollama_client
from backend.llm.prompts import ANALYST_SYSTEM, ANALYST_USER_TEMPLATE
from backend.upstox.market_data import get_market_data_manager, Candle

logger = logging.getLogger(__name__)


class MarketAnalystAgent(BaseAgent):
    """Continuously analyzes live candle data for entry/exit signals.

    Combines programmatic technical analysis with periodic LLM interpretation
    for nuanced market reading.
    """

    def __init__(self) -> None:
        super().__init__("market_analyst")
        self._signal_gen = SignalGenerator()
        self._instrument_keys: list[str] = []
        self._running = False
        self._last_llm_call: dict[str, float] = {}
        self._latest_signals: dict[str, TradingSignal] = {}

    async def start(self) -> None:
        self._running = True
        self._set_running("Initialized — waiting for instrument subscriptions")

    async def stop(self) -> None:
        self._running = False
        self._set_idle()

    def set_instruments(self, keys: list[str]) -> None:
        """Set the instruments to analyze (called after Scout picks)."""
        self._instrument_keys = keys
        self.logger.info("Analyst tracking %d instruments", len(keys))

    async def run_cycle(self) -> list[TradingSignal]:
        """Analyze all tracked instruments and generate signals."""
        if not self._instrument_keys:
            return []

        self._set_running("Analyzing instruments")
        cfg = get_config()
        mdm = get_market_data_manager()
        signals: list[TradingSignal] = []

        for inst_key in self._instrument_keys:
            try:
                # Get candle DataFrame from live buffer
                df = mdm.get_candle_df(inst_key)
                if df.empty or len(df) < 30:
                    continue

                # Step 1: Programmatic signal generation
                signal = self._signal_gen.analyze(inst_key, df)

                # Step 2: LLM enhancement (rate-limited per instrument)
                now = time.time()
                last_call = self._last_llm_call.get(inst_key, 0)
                if (
                    signal.action != SignalAction.HOLD
                    and now - last_call >= cfg.analyst.llm_analysis_interval_sec
                ):
                    enhanced = await self._llm_enhance(inst_key, signal)
                    if enhanced:
                        signal = enhanced
                    self._last_llm_call[inst_key] = now

                self._latest_signals[inst_key] = signal

                # Only publish actionable signals
                if signal.action != SignalAction.HOLD and signal.confidence >= cfg.risk.initial_confidence_threshold * 0.8:
                    signals.append(signal)

                    # Publish signal to event bus
                    event_bus = get_event_bus()
                    await event_bus.publish(CH_SIGNALS, signal.to_dict())
                    await event_bus.publish(CH_DASHBOARD, {
                        "type": "signal",
                        **signal.to_dict(),
                    })

                    # Log decision
                    get_trade_log().log_agent_decision(
                        agent_name=self.name,
                        decision_type="SIGNAL",
                        instrument_token=inst_key,
                        action=signal.action.value,
                        reasoning=signal.reasoning,
                        data_snapshot=json.dumps(signal.to_dict(), default=str),
                    )

            except Exception:
                self.logger.exception("Analysis failed for %s", inst_key)

        if signals:
            self._set_running(f"Generated {len(signals)} signals")
        else:
            self._set_running("No actionable signals")

        return signals

    async def _llm_enhance(self, inst_key: str, signal: TradingSignal) -> TradingSignal | None:
        """Enhance a signal with Ollama LLM interpretation."""
        try:
            ollama = get_ollama_client()
            if not ollama.is_available():
                return None

            mdm = get_market_data_manager()
            from backend.analysis.patterns import compute_support_resistance
            df = mdm.get_candle_df(inst_key)
            sr = compute_support_resistance(df)
            tick = mdm.get_latest_tick(inst_key)

            # Build current position info
            from backend.upstox.portfolio import get_portfolio_client
            from backend.db.trade_log import get_trade_log
            portfolio = get_portfolio_client()
            positions = portfolio.get_positions()
            current_pos = next(
                (p for p in positions if p.instrument_token == inst_key), None
            )
            pos_str = "FLAT"
            if current_pos and current_pos.quantity != 0:
                pos_str = f"{current_pos.side} {abs(current_pos.quantity)} @ {current_pos.average_price}"

            user_prompt = ANALYST_USER_TEMPLATE.format(
                instrument_token=inst_key,
                symbol=inst_key.split("|")[-1] if "|" in inst_key else inst_key,
                timestamp=datetime.now().strftime("%H:%M:%S"),
                price=signal.price,
                indicators_json=json.dumps(signal.indicators, default=str, indent=2),
                patterns_json=json.dumps(signal.patterns, default=str, indent=2),
                support_levels=sr.get("support", []),
                resistance_levels=sr.get("resistance", []),
                current_position=pos_str,
                today_pnl=f"₹{get_trade_log().get_today_pnl():.2f}",
            )

            result = ollama.chat_json([
                {"role": "system", "content": ANALYST_SYSTEM},
                {"role": "user", "content": user_prompt},
            ])

            if not result:
                return None

            action_str = result.get("action", "HOLD").upper()
            try:
                action = SignalAction(action_str)
            except ValueError:
                return None

            return TradingSignal(
                instrument_token=inst_key,
                action=action,
                confidence=float(result.get("confidence", signal.confidence)),
                price=signal.price,
                stop_loss=float(result.get("stop_loss", signal.stop_loss)),
                target=float(result.get("target", signal.target)),
                reasoning=result.get("reasoning", signal.reasoning),
                indicators=signal.indicators,
                patterns=signal.patterns,
            )
        except Exception:
            self.logger.exception("LLM enhancement failed for %s", inst_key)
            return None

    def get_latest_signal(self, inst_key: str) -> TradingSignal | None:
        return self._latest_signals.get(inst_key)

    def get_all_signals(self) -> dict[str, dict]:
        return {k: v.to_dict() for k, v in self._latest_signals.items()}
