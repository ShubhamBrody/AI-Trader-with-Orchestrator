"""Agent 3: Trade Executor — Order placement, SL/TP management, position tracking."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Any

from backend.agents.base import BaseAgent
from backend.analysis.signals import TradingSignal, SignalAction
from backend.core.config import get_config
from backend.core.events import get_event_bus, CH_ORDERS, CH_POSITIONS, CH_DASHBOARD, CH_AGENT_STATUS
from backend.db.models import Trade
from backend.db.trade_log import get_trade_log
from backend.upstox.orders import (
    get_order_client,
    OrderRequest,
    OrderType,
    ProductType,
    TransactionType,
    Validity,
)
from backend.upstox.portfolio import get_portfolio_client

logger = logging.getLogger(__name__)


class TradeExecutorAgent(BaseAgent):
    """Executes trades based on validated signals from Risk Manager.

    Responsibilities:
    - Convert signals to Upstox orders
    - Manage stop-loss and target orders
    - Track open positions
    - Handle trailing stop-losses
    - Square off positions before market close
    """

    def __init__(self) -> None:
        super().__init__("trade_executor")
        self._active_orders: dict[str, dict] = {}  # order_id → order info
        self._pending_signals: asyncio.Queue[dict] = asyncio.Queue()

    async def start(self) -> None:
        self._set_running("Initialized")
        # Subscribe to validated orders from Risk Manager
        event_bus = get_event_bus()
        event_bus.subscribe(CH_ORDERS, self._on_validated_signal)

    async def stop(self) -> None:
        self._set_idle()

    async def run_cycle(self) -> Any:
        """Process pending validated signals and execute orders."""
        executed = 0
        while not self._pending_signals.empty():
            try:
                signal_data = self._pending_signals.get_nowait()
                success = await self._execute_signal(signal_data)
                if success:
                    executed += 1
            except asyncio.QueueEmpty:
                break
            except Exception:
                self.logger.exception("Failed to execute signal")

        if executed > 0:
            self._set_running(f"Executed {executed} orders")

        return executed

    async def _on_validated_signal(self, channel: str, data: dict) -> None:
        """Receive validated signal from Risk Manager via event bus."""
        if data.get("approved"):
            await self._pending_signals.put(data)

    async def _execute_signal(self, signal_data: dict) -> bool:
        """Convert a validated signal into an Upstox order."""
        cfg = get_config()
        order_client = get_order_client()
        trade_log = get_trade_log()

        action = signal_data.get("action", "")
        inst_key = signal_data.get("instrument_token", "")
        price = float(signal_data.get("price", 0))
        stop_loss = float(signal_data.get("stop_loss", 0))
        target = float(signal_data.get("target", 0))
        quantity = int(signal_data.get("quantity", 0))
        confidence = float(signal_data.get("confidence", 0))

        if not all([action, inst_key, price, quantity]):
            self.logger.warning("Incomplete signal data: %s", signal_data)
            return False

        # Determine order type
        if cfg.trading.prefer_limit_orders:
            order_type = OrderType.LIMIT
        else:
            order_type = OrderType.MARKET

        # Map signal action to transaction type
        if action == "BUY":
            txn_type = TransactionType.BUY
        elif action == "SELL":
            txn_type = TransactionType.SELL
        else:
            return False

        # Place entry order
        order_req = OrderRequest(
            instrument_token=inst_key,
            quantity=quantity,
            transaction_type=txn_type,
            order_type=order_type,
            product=ProductType.INTRADAY,
            price=price,
            tag="ai_trader",
        )

        self._set_running(f"Placing {action} order for {inst_key}")
        result = await order_client.place_order(order_req)

        if not result.success:
            self.logger.error("Order failed: %s", result.message)
            trade_log.log_agent_decision(
                agent_name=self.name,
                decision_type="ORDER",
                instrument_token=inst_key,
                action=action,
                reasoning=f"Order failed: {result.message}",
                approved=False,
                rejection_reason=result.message,
            )
            return False

        # Log the trade
        trade = Trade(
            order_id=result.order_id,
            instrument_token=inst_key,
            symbol=inst_key.split("|")[-1] if "|" in inst_key else inst_key,
            transaction_type=action,
            product="I",
            order_type=order_type.value,
            quantity=quantity,
            price=price,
            status="PLACED",
            tag="ai_trader",
            signal_action=action,
            signal_confidence=confidence,
            signal_reasoning=signal_data.get("reasoning", ""),
            estimated_charges=float(signal_data.get("estimated_charges", 0)),
        )
        trade_log.log_trade(trade)

        # Track active order
        self._active_orders[result.order_id] = {
            "instrument_token": inst_key,
            "action": action,
            "price": price,
            "quantity": quantity,
            "stop_loss": stop_loss,
            "target": target,
            "order_id": result.order_id,
            "placed_at": datetime.now().isoformat(),
        }

        # Place stop-loss order
        if stop_loss > 0:
            sl_txn = TransactionType.SELL if action == "BUY" else TransactionType.BUY
            sl_req = OrderRequest(
                instrument_token=inst_key,
                quantity=quantity,
                transaction_type=sl_txn,
                order_type=OrderType.SL_M,
                product=ProductType.INTRADAY,
                price=0,  # SL-M doesn't need price
                trigger_price=stop_loss,
                tag="ai_trader_sl",
            )
            sl_result = await order_client.place_order(sl_req)
            if sl_result.success:
                self._active_orders[result.order_id]["sl_order_id"] = sl_result.order_id
                self.logger.info("SL order placed: %s @ %.2f", sl_result.order_id, stop_loss)

        # Publish to dashboard
        event_bus = get_event_bus()
        await event_bus.publish(CH_POSITIONS, {
            "type": "order_placed",
            "order_id": result.order_id,
            **self._active_orders[result.order_id],
        })
        await event_bus.publish(CH_DASHBOARD, {
            "type": "trade_executed",
            "instrument_token": inst_key,
            "action": action,
            "price": price,
            "quantity": quantity,
            "order_id": result.order_id,
            "timestamp": datetime.now().isoformat(),
        })

        trade_log.log_agent_decision(
            agent_name=self.name,
            decision_type="ORDER",
            instrument_token=inst_key,
            action=action,
            reasoning=f"Order placed: {result.order_id} @ {price}",
            data_snapshot=json.dumps(self._active_orders[result.order_id], default=str),
        )

        return True

    async def update_trailing_sl(self, inst_key: str, new_sl: float) -> bool:
        """Update stop-loss for an active position (trailing stop)."""
        order_client = get_order_client()
        for order_id, info in self._active_orders.items():
            if info["instrument_token"] == inst_key and "sl_order_id" in info:
                result = await order_client.modify_order(
                    order_id=info["sl_order_id"],
                    trigger_price=new_sl,
                )
                if result.success:
                    info["stop_loss"] = new_sl
                    self.logger.info("Trailing SL updated for %s: %.2f", inst_key, new_sl)
                    return True
        return False

    async def squareoff_all(self) -> None:
        """Emergency: close all open intraday positions."""
        self._set_running("SQUARING OFF ALL POSITIONS")
        order_client = get_order_client()
        result = await order_client.exit_all_positions()
        self.logger.warning("Squareoff all: %s", result.message)

        get_trade_log().log_agent_decision(
            agent_name=self.name,
            decision_type="SQUAREOFF",
            action="EXIT_ALL",
            reasoning="End of day squareoff / Emergency",
        )

        # Publish to dashboard
        event_bus = get_event_bus()
        await event_bus.publish(CH_DASHBOARD, {
            "type": "squareoff_all",
            "timestamp": datetime.now().isoformat(),
            "success": result.success,
        })

    async def check_trailing_stops(self) -> None:
        """Trail stop-losses for all active orders using the 20-EMA method.

        Rules:
        - BUY:  trail SL to just below the 20-period EMA (EMA acts as dynamic support)
        - SELL: trail SL to just above the 20-period EMA (EMA acts as dynamic resistance)
        - Fallback: if EMA unavailable, trail at 50% of favourable move
        - NEVER move SL against the trade direction
        - Only trail after price has moved at least 1× risk in our favour
        """
        from backend.upstox.market_data import get_market_data_manager
        from backend.analysis.indicators import compute_ema
        mdm = get_market_data_manager()
        event_bus = get_event_bus()

        for order_id, info in list(self._active_orders.items()):
            if "sl_order_id" not in info:
                continue

            inst_key = info["instrument_token"]
            tick = mdm.get_latest_tick(inst_key)
            if not tick:
                continue

            current_price = tick.ltp if hasattr(tick, "ltp") else tick.get("ltp", 0)
            if not current_price:
                continue

            entry_price = info["price"]
            old_sl = info["stop_loss"]
            action = info["action"]

            # Compute EMA-20 from live candle buffer for dynamic trailing
            df = mdm.get_candle_df(inst_key)
            ema_20_sl = None
            if not df.empty and len(df) >= 20:
                ema_series = compute_ema(df, 20)
                ema_val = float(ema_series.iloc[-1]) if not ema_series.empty else None
                if ema_val and ema_val > 0:
                    # Place SL just below/above EMA-20 (0.1% buffer)
                    buffer = ema_val * 0.001
                    if action == "BUY":
                        ema_20_sl = round(ema_val - buffer, 2)
                    elif action == "SELL":
                        ema_20_sl = round(ema_val + buffer, 2)

            if action == "BUY":
                move = current_price - entry_price
                risk = entry_price - old_sl
                if move < risk:
                    continue  # Wait until price moves at least 1× risk

                # Prefer EMA-20 trailing, fallback to 50% of move
                if ema_20_sl and ema_20_sl > old_sl and ema_20_sl < current_price:
                    new_sl = ema_20_sl
                    method = "EMA-20 trailing"
                else:
                    new_sl = round(entry_price + move * 0.5, 2)
                    method = "50% move trailing"

                if new_sl <= old_sl:
                    continue  # never weaken the SL

            elif action == "SELL":
                move = entry_price - current_price
                risk = old_sl - entry_price
                if move < risk:
                    continue

                if ema_20_sl and ema_20_sl < old_sl and ema_20_sl > current_price:
                    new_sl = ema_20_sl
                    method = "EMA-20 trailing"
                else:
                    new_sl = round(entry_price - move * 0.5, 2)
                    method = "50% move trailing"

                if new_sl >= old_sl:
                    continue
            else:
                continue

            ok = await self.update_trailing_sl(inst_key, new_sl)
            if ok:
                await event_bus.publish(CH_DASHBOARD, {
                    "type": "trailing_sl_update",
                    "instrument_token": inst_key,
                    "action": action,
                    "old_sl": old_sl,
                    "new_sl": new_sl,
                    "current_price": current_price,
                    "method": method,
                    "timestamp": datetime.now().isoformat(),
                })

    def get_active_orders(self) -> dict[str, dict]:
        return self._active_orders.copy()
