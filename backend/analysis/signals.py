"""Signal generation from technical analysis — combines indicators + patterns."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd

from backend.analysis.indicators import (
    compute_all_indicators,
    compute_opening_range,
    compute_swing_levels,
)
from backend.analysis.patterns import detect_patterns, get_active_patterns, compute_support_resistance

logger = logging.getLogger(__name__)


class SignalAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


@dataclass
class TradingSignal:
    instrument_token: str
    action: SignalAction
    confidence: float  # 0.0 to 1.0
    price: float
    stop_loss: float
    target: float
    reasoning: str
    indicators: dict[str, Any] = field(default_factory=dict)
    patterns: list[dict] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def risk_reward_ratio(self) -> float:
        if self.action == SignalAction.BUY:
            risk = self.price - self.stop_loss
            reward = self.target - self.price
        elif self.action == SignalAction.SELL:
            risk = self.stop_loss - self.price
            reward = self.price - self.target
        else:
            return 0.0
        return reward / risk if risk > 0 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "instrument_token": self.instrument_token,
            "action": self.action.value,
            "confidence": round(self.confidence, 3),
            "price": self.price,
            "stop_loss": self.stop_loss,
            "target": self.target,
            "risk_reward": round(self.risk_reward_ratio, 2),
            "reasoning": self.reasoning,
            "indicators": self.indicators,
            "patterns": self.patterns,
            "timestamp": self.timestamp.isoformat(),
        }


class SignalGenerator:
    """Rules-based signal generator — zero emotion, pure mathematical filters.

    A BUY is triggered ONLY when ALL of the following align simultaneously:
      1. Trend Confirmation  — price > VWAP AND price > EMA-20
      2. Momentum Agreement  — RSI breaking above 50 (not yet 70) OR MACD bullish crossover
      3. Volume Spike         — current candle volume > 1.5× average of last 10 candles
      4. Breakout Confirmation — price closes above the Opening Range high (first 30 min)

    A SELL is the mirror: price < VWAP & < EMA-20, RSI < 50, volume spike,
    price below OR low.

    SL is calculated via ATR (1.5 × ATR below entry) or structural (below
    recent swing low / VWAP), whichever is tighter.

    TP is set at a minimum 2:1 risk-to-reward ratio, capped at the nearest
    resistance level.
    """

    # ── Configurable thresholds ────────────────────────────
    RSI_BULL_MIN = 50         # RSI must be above this for BUY
    RSI_OVERBOUGHT = 70       # Reject BUY if RSI already here
    RSI_BEAR_MAX = 50         # RSI must be below this for SELL
    RSI_OVERSOLD = 30         # Reject SELL if RSI already here
    VOLUME_SPIKE_RATIO = 1.5  # Current candle vs avg last 10
    ATR_SL_MULTIPLIER = 1.5   # SL = entry ± ATR × this
    MIN_RISK_REWARD = 2.0     # Minimum R:R for TP
    PREFERRED_RISK_REWARD = 3.0  # Preferred R:R when resistance allows
    OPENING_RANGE_MINUTES = 30   # First N minutes for ORB

    def analyze(self, instrument_token: str, df: pd.DataFrame) -> TradingSignal:
        """Run strict rules-based analysis.

        Every condition is a hard gate — if ANY fails, the result is HOLD.
        """
        if df.empty or len(df) < 30:
            return self._hold_signal(instrument_token, 0.0, "Insufficient data (<30 candles)")

        # ── Step 0: Compute all indicators ─────────────────
        analyzed = compute_all_indicators(df)
        analyzed = detect_patterns(analyzed)

        latest = analyzed.iloc[-1]
        prev = analyzed.iloc[-2] if len(analyzed) > 1 else latest
        price = float(latest["close"])

        indicators = self._extract_indicators(latest)
        patterns = get_active_patterns(analyzed, lookback=3)
        sr_levels = compute_support_resistance(df)
        swing = compute_swing_levels(df)
        opening_range = compute_opening_range(df, self.OPENING_RANGE_MINUTES)

        # Key values
        vwap = indicators.get("vwap", price)
        ema_20 = indicators.get("ema_20", price)
        rsi = indicators.get("rsi", 50)
        macd_hist = indicators.get("macd_histogram", 0)
        prev_macd_hist = float(prev.get("macd_histogram", 0)) if "macd_histogram" in prev.index else 0
        vol_spike = indicators.get("volume_spike_ratio", 1.0) or 1.0
        atr = indicators.get("atr", price * 0.01) or price * 0.01

        or_high = opening_range["or_high"]
        or_low = opening_range["or_low"]

        # ── Evaluate BUY conditions ────────────────────────
        buy_reasons = []
        buy_pass = True

        # Condition 1: Trend — price > VWAP AND price > EMA-20
        if price > vwap and price > ema_20:
            buy_reasons.append(f"Trend OK: price {price:.2f} > VWAP {vwap:.2f} & EMA20 {ema_20:.2f}")
        else:
            buy_pass = False

        # Condition 2: Momentum — RSI above 50 (not overbought) OR MACD bullish cross
        rsi_momentum_bull = self.RSI_BULL_MIN < rsi < self.RSI_OVERBOUGHT
        macd_bull_cross = macd_hist > 0 and prev_macd_hist <= 0

        if rsi_momentum_bull:
            buy_reasons.append(f"RSI momentum: {rsi:.1f} (above 50, below 70)")
        if macd_bull_cross:
            buy_reasons.append("MACD bullish crossover")
        if not (rsi_momentum_bull or macd_bull_cross):
            buy_pass = False

        # Condition 3: Volume spike
        if vol_spike >= self.VOLUME_SPIKE_RATIO:
            buy_reasons.append(f"Volume spike: {vol_spike:.1f}× avg")
        else:
            buy_pass = False

        # Condition 4: Breakout — price closed above Opening Range high
        if or_high > 0 and price > or_high:
            buy_reasons.append(f"ORB confirmed: price {price:.2f} > OR high {or_high:.2f}")
        elif or_high > 0:
            buy_pass = False

        # ── Evaluate SELL conditions ───────────────────────
        sell_reasons = []
        sell_pass = True

        # Condition 1: Trend — price < VWAP AND price < EMA-20
        if price < vwap and price < ema_20:
            sell_reasons.append(f"Trend OK: price {price:.2f} < VWAP {vwap:.2f} & EMA20 {ema_20:.2f}")
        else:
            sell_pass = False

        # Condition 2: Momentum — RSI below 50 (not oversold) OR MACD bearish cross
        rsi_momentum_bear = self.RSI_OVERSOLD < rsi < self.RSI_BEAR_MAX
        macd_bear_cross = macd_hist < 0 and prev_macd_hist >= 0

        if rsi_momentum_bear:
            sell_reasons.append(f"RSI momentum: {rsi:.1f} (below 50, above 30)")
        if macd_bear_cross:
            sell_reasons.append("MACD bearish crossover")
        if not (rsi_momentum_bear or macd_bear_cross):
            sell_pass = False

        # Condition 3: Volume spike
        if vol_spike >= self.VOLUME_SPIKE_RATIO:
            sell_reasons.append(f"Volume spike: {vol_spike:.1f}× avg")
        else:
            sell_pass = False

        # Condition 4: Breakdown — price closed below Opening Range low
        if or_low > 0 and price < or_low:
            sell_reasons.append(f"ORB breakdown: price {price:.2f} < OR low {or_low:.2f}")
        elif or_low > 0:
            sell_pass = False

        # ── Determine signal ───────────────────────────────
        if buy_pass and not sell_pass:
            sl, sl_method = self._compute_sl_buy(price, atr, swing, vwap)
            tp, tp_method = self._compute_tp_buy(price, sl, atr, sr_levels)
            risk = price - sl
            reward = tp - price
            rr = reward / risk if risk > 0 else 0

            # Candlestick pattern bonus
            pattern_reasons = [f"Pattern: {p['pattern']}" for p in patterns if p["signal"] == "BULLISH"]
            buy_reasons.extend(pattern_reasons)
            buy_reasons.append(f"SL: {sl:.2f} ({sl_method})")
            buy_reasons.append(f"TP: {tp:.2f} ({tp_method}, R:R={rr:.1f})")

            # Confidence: base 0.6 + bonuses
            confidence = 0.60
            if rsi_momentum_bull and macd_bull_cross:
                confidence += 0.10  # Both momentum signals agree
            if pattern_reasons:
                confidence += 0.05
            if rr >= self.PREFERRED_RISK_REWARD:
                confidence += 0.05
            confidence = min(confidence, 0.95)

            return TradingSignal(
                instrument_token=instrument_token,
                action=SignalAction.BUY,
                confidence=confidence,
                price=price,
                stop_loss=round(sl, 2),
                target=round(tp, 2),
                reasoning=" | ".join(buy_reasons),
                indicators=indicators,
                patterns=patterns,
            )

        elif sell_pass and not buy_pass:
            sl, sl_method = self._compute_sl_sell(price, atr, swing, vwap)
            tp, tp_method = self._compute_tp_sell(price, sl, atr, sr_levels)
            risk = sl - price
            reward = price - tp
            rr = reward / risk if risk > 0 else 0

            pattern_reasons = [f"Pattern: {p['pattern']}" for p in patterns if p["signal"] == "BEARISH"]
            sell_reasons.extend(pattern_reasons)
            sell_reasons.append(f"SL: {sl:.2f} ({sl_method})")
            sell_reasons.append(f"TP: {tp:.2f} ({tp_method}, R:R={rr:.1f})")

            confidence = 0.60
            if rsi_momentum_bear and macd_bear_cross:
                confidence += 0.10
            if pattern_reasons:
                confidence += 0.05
            if rr >= self.PREFERRED_RISK_REWARD:
                confidence += 0.05
            confidence = min(confidence, 0.95)

            return TradingSignal(
                instrument_token=instrument_token,
                action=SignalAction.SELL,
                confidence=confidence,
                price=price,
                stop_loss=round(sl, 2),
                target=round(tp, 2),
                reasoning=" | ".join(sell_reasons),
                indicators=indicators,
                patterns=patterns,
            )

        else:
            # Compile why we held
            hold_reasons = []
            if not buy_pass and not sell_pass:
                hold_reasons.append("No directional alignment")
            if buy_pass and sell_pass:
                hold_reasons.append("Conflicting BUY+SELL signals")
            if price <= vwap and price >= ema_20:
                hold_reasons.append("Price between VWAP and EMA20")
            if self.RSI_OVERSOLD <= rsi <= self.RSI_BULL_MIN:
                hold_reasons.append(f"RSI neutral ({rsi:.1f})")
            if vol_spike < self.VOLUME_SPIKE_RATIO:
                hold_reasons.append(f"No volume spike ({vol_spike:.1f}×)")
            if or_high > 0 and or_low <= price <= or_high:
                hold_reasons.append("Price inside Opening Range")

            return self._hold_signal(
                instrument_token, price,
                " | ".join(hold_reasons) or "Mixed signals — all conditions not met",
            )

    # ── SL Calculation (BUY) ───────────────────────────────

    def _compute_sl_buy(
        self, price: float, atr: float, swing: dict, vwap: float
    ) -> tuple[float, str]:
        """Stop Loss for BUY: the HIGHER of ATR-based and structural SL.

        ATR Method : price - 1.5 × ATR
        Structural : 1 tick below the most recent swing low, OR below VWAP
        Use the tighter (higher) SL to minimize risk.
        """
        sl_atr = price - (self.ATR_SL_MULTIPLIER * atr)

        sl_structural = min(
            swing.get("swing_low", sl_atr),
            vwap if vwap < price else sl_atr,
        )
        # 1 tick below structural level
        tick_size = price * 0.0005  # ~0.05% tick approximation
        sl_structural -= tick_size

        # Use the tighter (higher) SL
        if sl_structural > sl_atr and sl_structural < price:
            return sl_structural, "Structural (swing low / VWAP)"
        return sl_atr, f"ATR ({self.ATR_SL_MULTIPLIER}× ATR)"

    # ── SL Calculation (SELL) ──────────────────────────────

    def _compute_sl_sell(
        self, price: float, atr: float, swing: dict, vwap: float
    ) -> tuple[float, str]:
        """Stop Loss for SELL: the LOWER of ATR-based and structural SL."""
        sl_atr = price + (self.ATR_SL_MULTIPLIER * atr)

        sl_structural = max(
            swing.get("swing_high", sl_atr),
            vwap if vwap > price else sl_atr,
        )
        tick_size = price * 0.0005
        sl_structural += tick_size

        if sl_structural < sl_atr and sl_structural > price:
            return sl_structural, "Structural (swing high / VWAP)"
        return sl_atr, f"ATR ({self.ATR_SL_MULTIPLIER}× ATR)"

    # ── TP Calculation (BUY) ───────────────────────────────

    def _compute_tp_buy(
        self, price: float, sl: float, atr: float, sr_levels: dict
    ) -> tuple[float, str]:
        """Take Profit for BUY:
        - Fixed R:R method: min 2:1, prefer 3:1
        - Resistance method: just below nearest resistance
        - Use whichever is more conservative.
        """
        risk = price - sl
        if risk <= 0:
            risk = atr

        tp_rr = price + (self.MIN_RISK_REWARD * risk)
        method = f"R:R {self.MIN_RISK_REWARD}:1"

        # Check if resistance is within the R:R range
        for r in sorted(sr_levels.get("resistance", [])):
            if r > price:
                tp_resistance = r - (price * 0.001)  # just below resistance
                if tp_resistance >= price + (self.MIN_RISK_REWARD * risk):
                    # Resistance is at or beyond min R:R — use it
                    return tp_resistance, f"Resistance @ {r:.2f}"
                elif tp_resistance > price + risk:
                    # Resistance is above 1:1 but below 2:1
                    # Still use 2:1 R:R (we don't compromise on minimum R:R)
                    break

        # Try preferred 3:1 if no resistance blocks it
        tp_preferred = price + (self.PREFERRED_RISK_REWARD * risk)
        blocked = any(
            price < r < tp_preferred
            for r in sr_levels.get("resistance", [])
        )
        if not blocked:
            return tp_preferred, f"R:R {self.PREFERRED_RISK_REWARD}:1"

        return tp_rr, method

    # ── TP Calculation (SELL) ──────────────────────────────

    def _compute_tp_sell(
        self, price: float, sl: float, atr: float, sr_levels: dict
    ) -> tuple[float, str]:
        """Take Profit for SELL — mirror of buy TP logic."""
        risk = sl - price
        if risk <= 0:
            risk = atr

        tp_rr = price - (self.MIN_RISK_REWARD * risk)
        method = f"R:R {self.MIN_RISK_REWARD}:1"

        for s in sorted(sr_levels.get("support", []), reverse=True):
            if s < price:
                tp_support = s + (price * 0.001)
                if tp_support <= price - (self.MIN_RISK_REWARD * risk):
                    return tp_support, f"Support @ {s:.2f}"
                elif tp_support < price - risk:
                    break

        tp_preferred = price - (self.PREFERRED_RISK_REWARD * risk)
        blocked = any(
            tp_preferred < s < price
            for s in sr_levels.get("support", [])
        )
        if not blocked:
            return tp_preferred, f"R:R {self.PREFERRED_RISK_REWARD}:1"

        return tp_rr, method

    def _hold_signal(self, token: str, price: float, reason: str) -> TradingSignal:
        return TradingSignal(
            instrument_token=token,
            action=SignalAction.HOLD,
            confidence=0.0,
            price=price,
            stop_loss=0.0,
            target=0.0,
            reasoning=reason,
        )

    def _extract_indicators(self, row: pd.Series) -> dict[str, Any]:
        keys = [
            "rsi", "macd", "macd_signal", "macd_histogram",
            "ema_9", "ema_20", "ema_21", "ema_50", "vwap",
            "bb_upper", "bb_middle", "bb_lower",
            "supertrend", "supertrend_dir", "atr",
            "avg_volume", "relative_volume", "volume_spike_ratio",
        ]
        result = {}
        for k in keys:
            if k in row.index:
                val = row[k]
                result[k] = round(float(val), 4) if pd.notna(val) else None
        return result
