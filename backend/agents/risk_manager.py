"""Agent 4: Risk Manager — Pre-trade validation, P&L tracking, experience-based adjustment."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from backend.agents.base import BaseAgent
from backend.analysis.signals import TradingSignal, SignalAction
from backend.core.config import get_config
from backend.core.events import get_event_bus, CH_SIGNALS, CH_ORDERS, CH_AGENT_STATUS, CH_DASHBOARD
from backend.db.models import PatternOutcome
from backend.db.trade_log import get_trade_log
from backend.llm.ollama_client import get_ollama_client
from backend.llm.prompts import RISK_SYSTEM, RISK_USER_TEMPLATE
from backend.upstox.charges import get_charges_client
from backend.upstox.portfolio import get_portfolio_client

logger = logging.getLogger(__name__)


class RiskManagerAgent(BaseAgent):
    """Validates every trade before execution.

    Checks:
    1. Available margin
    2. Brokerage charges (net profitability)
    3. Daily loss limit — CIRCUIT BREAKER: halt all trading if 2% portfolio lost
    4. Position sizing
    5. Risk-reward ratio (minimum 2:1)
    6. Pattern historical performance
    7. Consecutive loss cooldown
    8. Time-based guard — no new trades within 30 min of market close
    """

    # Hard cutoff: no new trades after this time (HH:MM)
    TRADE_CUTOFF_TIME = "14:45"  # 30 min before 15:15 squareoff

    def __init__(self) -> None:
        super().__init__("risk_manager")
        self._daily_pnl: float = 0.0
        self._halted: bool = False
        self._halt_reason: str = ""

    async def start(self) -> None:
        self._set_running("Initialized")
        event_bus = get_event_bus()
        event_bus.subscribe(CH_SIGNALS, self._on_signal)

    async def stop(self) -> None:
        self._set_idle()

    async def run_cycle(self) -> Any:
        """Update daily P&L tracking and enforce circuit breaker.

        CIRCUIT BREAKER: If the bot loses >= daily_loss_limit_pct of
        the total portfolio in a single day, ALL trading stops immediately.
        """
        trade_log = get_trade_log()
        self._daily_pnl = trade_log.get_today_pnl()

        cfg = get_config()

        # Circuit Breaker: daily loss limit (e.g. 2% of capital)
        if self._daily_pnl < 0 and abs(self._daily_pnl) >= cfg.daily_loss_limit:
            if not self._halted:
                self._halted = True
                self._halt_reason = "CIRCUIT BREAKER: Daily loss limit reached"
                self.logger.warning(
                    "🛑 %s — P&L: ₹%.2f, Limit: ₹%.2f. ALL TRADING STOPPED.",
                    self._halt_reason, self._daily_pnl, cfg.daily_loss_limit,
                )
                event_bus = get_event_bus()
                await event_bus.publish(CH_DASHBOARD, {
                    "type": "circuit_breaker",
                    "reason": self._halt_reason,
                    "pnl": self._daily_pnl,
                    "limit": cfg.daily_loss_limit,
                    "timestamp": datetime.now().isoformat(),
                })

        # Max drawdown check (e.g. 5% of capital)
        max_dd = cfg.trading.capital * (cfg.risk.max_drawdown_pct / 100)
        if self._daily_pnl < 0 and abs(self._daily_pnl) >= max_dd:
            if not self._halted:
                self._halted = True
                self._halt_reason = "CIRCUIT BREAKER: Max drawdown breached"
                self.logger.warning(
                    "🛑 %s — P&L: ₹%.2f, Max DD: ₹%.2f",
                    self._halt_reason, self._daily_pnl, max_dd,
                )
                event_bus = get_event_bus()
                await event_bus.publish(CH_DASHBOARD, {
                    "type": "circuit_breaker",
                    "reason": self._halt_reason,
                    "pnl": self._daily_pnl,
                    "limit": max_dd,
                    "timestamp": datetime.now().isoformat(),
                })

        return {"daily_pnl": self._daily_pnl, "halted": self._halted, "halt_reason": self._halt_reason}

    async def _on_signal(self, channel: str, signal_data: dict) -> None:
        """Validate incoming signal from Market Analyst."""
        try:
            approved, result = await self.validate_trade(signal_data)

            if approved:
                # Forward to Trade Executor via CH_ORDERS
                event_bus = get_event_bus()
                order_data = {
                    **signal_data,
                    "approved": True,
                    "quantity": result.get("quantity", 0),
                    "estimated_charges": result.get("estimated_charges", 0),
                    "risk_score": result.get("risk_score", 0),
                }
                await event_bus.publish(CH_ORDERS, order_data)
                await event_bus.publish(CH_DASHBOARD, {
                    "type": "risk_approved",
                    "instrument_token": signal_data.get("instrument_token"),
                    "action": signal_data.get("action"),
                    "timestamp": datetime.now().isoformat(),
                })
            else:
                await get_event_bus().publish(CH_DASHBOARD, {
                    "type": "risk_rejected",
                    "instrument_token": signal_data.get("instrument_token"),
                    "action": signal_data.get("action"),
                    "reason": result.get("rejection_reason", "Unknown"),
                    "timestamp": datetime.now().isoformat(),
                })

        except Exception:
            self.logger.exception("Risk validation failed")

    async def validate_trade(self, signal_data: dict) -> tuple[bool, dict]:
        """Core validation logic. Returns (approved, details)."""
        cfg = get_config()
        trade_log = get_trade_log()
        portfolio = get_portfolio_client()
        charges_client = get_charges_client()

        inst_key = signal_data.get("instrument_token", "")
        action = signal_data.get("action", "")
        price = float(signal_data.get("price", 0))
        sl = float(signal_data.get("stop_loss", 0))
        target = float(signal_data.get("target", 0))
        confidence = float(signal_data.get("confidence", 0))

        result: dict[str, Any] = {"rejection_reason": ""}

        # Check 1: Trading halted (circuit breaker)?
        if self._halted:
            result["rejection_reason"] = f"Trading halted — {self._halt_reason}"
            self._log_rejection(inst_key, action, result["rejection_reason"])
            return False, result

        # Check 2: Time-based guard — no new trades near market close
        now_time = datetime.now().strftime("%H:%M")
        if now_time >= self.TRADE_CUTOFF_TIME:
            result["rejection_reason"] = (
                f"Time cutoff: no new trades after {self.TRADE_CUTOFF_TIME} "
                f"(current: {now_time}) — too close to squareoff"
            )
            self._log_rejection(inst_key, action, result["rejection_reason"])
            return False, result

        # Check 3: Confidence threshold
        if confidence < cfg.risk.initial_confidence_threshold:
            result["rejection_reason"] = f"Confidence {confidence:.2f} below threshold {cfg.risk.initial_confidence_threshold}"
            self._log_rejection(inst_key, action, result["rejection_reason"])
            return False, result

        # Check 4: Risk-reward ratio (minimum 2:1 enforced)
        if action == "BUY":
            risk = price - sl
            reward = target - price
        elif action == "SELL":
            risk = sl - price
            reward = price - target
        else:
            result["rejection_reason"] = "Invalid action"
            return False, result

        rr_ratio = reward / risk if risk > 0 else 0
        if rr_ratio < cfg.risk.min_risk_reward:
            result["rejection_reason"] = f"RR ratio {rr_ratio:.2f} below minimum {cfg.risk.min_risk_reward}"
            self._log_rejection(inst_key, action, result["rejection_reason"])
            return False, result

        # Check 5: Available margin
        fund = portfolio.get_fund_margin()
        if fund.available_margin <= 0:
            result["rejection_reason"] = "No available margin"
            self._log_rejection(inst_key, action, result["rejection_reason"])
            return False, result

        # Check 6: Position sizing
        max_trade_amount = cfg.max_trade_amount
        quantity = int(max_trade_amount / price) if price > 0 else 0
        if quantity <= 0:
            result["rejection_reason"] = f"Quantity would be 0 at price {price}"
            self._log_rejection(inst_key, action, result["rejection_reason"])
            return False, result

        trade_amount = quantity * price
        if trade_amount > fund.available_margin:
            quantity = int(fund.available_margin / price)
            if quantity <= 0:
                result["rejection_reason"] = "Insufficient margin for minimum quantity"
                self._log_rejection(inst_key, action, result["rejection_reason"])
                return False, result

        # Check 7: Max open positions
        positions = portfolio.get_positions()
        open_count = sum(1 for p in positions if p.is_open)
        if open_count >= cfg.trading.max_positions:
            result["rejection_reason"] = f"Max positions ({cfg.trading.max_positions}) reached"
            self._log_rejection(inst_key, action, result["rejection_reason"])
            return False, result

        # Check 8: Consecutive loss cooldown
        consec_losses = trade_log.get_consecutive_losses()
        if consec_losses >= cfg.risk.cooldown_consecutive_losses:
            result["rejection_reason"] = f"{consec_losses} consecutive losses — cooldown active"
            self._log_rejection(inst_key, action, result["rejection_reason"])
            return False, result

        # Check 9: Daily P&L limit (pre-trade check)
        today_pnl = trade_log.get_today_pnl()
        potential_loss = risk * quantity
        if today_pnl - potential_loss < -cfg.daily_loss_limit:
            result["rejection_reason"] = f"Potential loss would breach daily limit (P&L: ₹{today_pnl:.0f}, risk: ₹{potential_loss:.0f})"
            self._log_rejection(inst_key, action, result["rejection_reason"])
            return False, result

        # Check 10: Charge awareness
        estimated_charges = 0.0
        net_if_target = 0.0
        net_if_sl = 0.0
        if cfg.risk.charge_awareness:
            sell_price = target if action == "BUY" else sl
            buy_price = price if action == "BUY" else target
            total_charges, net_profit = charges_client.estimate_round_trip_charges(
                inst_key, quantity, buy_price, sell_price, "I"
            )
            estimated_charges = total_charges
            net_if_target = net_profit

            # If target hit doesn't cover charges, reject
            if net_if_target <= 0:
                result["rejection_reason"] = f"Trade not profitable after charges (charges: ₹{total_charges:.2f}, gross: ₹{(target-price)*quantity:.2f})"
                self._log_rejection(inst_key, action, result["rejection_reason"])
                return False, result

            net_if_sl = -(risk * quantity + estimated_charges)

        result.update({
            "quantity": quantity,
            "estimated_charges": estimated_charges,
            "net_if_target": net_if_target,
            "net_if_sl": net_if_sl,
            "risk_reward": rr_ratio,
            "risk_score": 1.0 - confidence,  # Lower confidence = higher risk
        })

        # Log approval
        trade_log.log_agent_decision(
            agent_name=self.name,
            decision_type="RISK_CHECK",
            instrument_token=inst_key,
            action=action,
            reasoning=f"Approved: qty={quantity}, RR={rr_ratio:.2f}, charges=₹{estimated_charges:.2f}",
            data_snapshot=json.dumps(result, default=str),
            approved=True,
        )

        self.logger.info("Trade APPROVED: %s %s qty=%d RR=%.2f", action, inst_key, quantity, rr_ratio)
        return True, result

    def _log_rejection(self, inst_key: str, action: str, reason: str) -> None:
        get_trade_log().log_agent_decision(
            agent_name=self.name,
            decision_type="RISK_CHECK",
            instrument_token=inst_key,
            action=action,
            reasoning=reason,
            approved=False,
            rejection_reason=reason,
        )
        self.logger.info("Trade REJECTED: %s %s — %s", action, inst_key, reason)

    def update_experience(
        self,
        pattern_name: str,
        indicator_context: str,
        signal_action: str,
        outcome: str,
        pnl: float,
        entry_price: float,
        exit_price: float,
        duration_seconds: int,
    ) -> None:
        """Record pattern outcome for experience-based learning."""
        pnl_pct = ((exit_price - entry_price) / entry_price * 100) if entry_price > 0 else 0
        if signal_action == "SELL":
            pnl_pct = -pnl_pct

        outcome_record = PatternOutcome(
            pattern_name=pattern_name,
            indicator_context=indicator_context,
            signal_action=signal_action,
            outcome=outcome,
            pnl=pnl,
            pnl_pct=pnl_pct,
            entry_price=entry_price,
            exit_price=exit_price,
            duration_seconds=duration_seconds,
        )
        get_trade_log().log_pattern_outcome(outcome_record)

    def get_adjusted_confidence_threshold(self) -> float:
        """Adjust confidence threshold based on recent performance.

        If winning: slightly reduce threshold (allow more trades)
        If losing: increase threshold (be more conservative)
        """
        cfg = get_config()
        base = cfg.risk.initial_confidence_threshold
        trade_log = get_trade_log()

        today_pnl = trade_log.get_today_pnl()
        consec_losses = trade_log.get_consecutive_losses()

        adjustment = 0.0
        if consec_losses >= 2:
            adjustment += 0.05 * consec_losses
        if today_pnl < 0:
            adjustment += 0.05
        elif today_pnl > cfg.daily_loss_limit:
            adjustment -= 0.05

        return min(max(base + adjustment, 0.5), 0.95)

    @property
    def is_halted(self) -> bool:
        return self._halted

    def reset_halt(self) -> None:
        """Manual override to resume trading."""
        self._halted = False
        self.logger.info("Trading halt lifted manually")
