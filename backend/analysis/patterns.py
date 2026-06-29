"""Candlestick pattern detection on OHLCV DataFrames."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


def detect_patterns(df: pd.DataFrame) -> pd.DataFrame:
    """Detect common candlestick patterns. Returns DataFrame with pattern columns.

    Each pattern column contains:
      1 = bullish signal
     -1 = bearish signal
      0 = no pattern
    """
    if df.empty or len(df) < 3:
        return df

    result = df.copy()
    o = df["open"]
    h = df["high"]
    l = df["low"]
    c = df["close"]
    body = (c - o).abs()
    upper_shadow = h - pd.concat([o, c], axis=1).max(axis=1)
    lower_shadow = pd.concat([o, c], axis=1).min(axis=1) - l
    avg_body = body.rolling(10).mean()

    # ── Single candle patterns ─────────────────────────────

    # Doji: very small body relative to range
    range_ = h - l
    result["doji"] = ((body < range_ * 0.1) & (range_ > 0)).astype(int)

    # Hammer: small body at top, long lower shadow (bullish reversal)
    result["hammer"] = (
        (lower_shadow > body * 2) &
        (upper_shadow < body * 0.5) &
        (c > o)  # green candle
    ).astype(int)

    # Inverted Hammer: small body at bottom, long upper shadow
    result["inverted_hammer"] = (
        (upper_shadow > body * 2) &
        (lower_shadow < body * 0.5) &
        (c < o)  # red candle
    ).astype(int) * -1  # bearish

    # Shooting Star (bearish hammer at top of uptrend)
    result["shooting_star"] = (
        (upper_shadow > body * 2) &
        (lower_shadow < body * 0.5) &
        (c < o) &
        (c.shift(1) < c.shift(2))  # preceded by upward movement
    ).astype(int) * -1

    # Marubozu: very small shadows (strong directional candle)
    result["marubozu"] = np.where(
        (upper_shadow < body * 0.05) & (lower_shadow < body * 0.05) & (body > avg_body),
        np.where(c > o, 1, -1),
        0
    )

    # ── Two candle patterns ────────────────────────────────

    # Bullish Engulfing
    prev_bearish = c.shift(1) < o.shift(1)
    curr_bullish = c > o
    engulf_body = (o < c.shift(1)) & (c > o.shift(1))
    result["bullish_engulfing"] = (prev_bearish & curr_bullish & engulf_body).astype(int)

    # Bearish Engulfing
    prev_bullish = c.shift(1) > o.shift(1)
    curr_bearish = c < o
    engulf_body_bear = (o > c.shift(1)) & (c < o.shift(1))
    result["bearish_engulfing"] = (prev_bullish & curr_bearish & engulf_body_bear).astype(int) * -1

    # Tweezer Bottom (bullish): two candles with same low
    result["tweezer_bottom"] = (
        (l.round(2) == l.shift(1).round(2)) &
        (c > o) &
        (c.shift(1) < o.shift(1))
    ).astype(int)

    # Tweezer Top (bearish)
    result["tweezer_top"] = (
        (h.round(2) == h.shift(1).round(2)) &
        (c < o) &
        (c.shift(1) > o.shift(1))
    ).astype(int) * -1

    # ── Three candle patterns ──────────────────────────────

    # Morning Star (bullish reversal)
    first_bearish = c.shift(2) < o.shift(2)
    small_middle = body.shift(1) < body.shift(2) * 0.3
    third_bullish = (c > o) & (c > (o.shift(2) + c.shift(2)) / 2)
    result["morning_star"] = (first_bearish & small_middle & third_bullish).astype(int)

    # Evening Star (bearish reversal)
    first_bullish = c.shift(2) > o.shift(2)
    third_bearish = (c < o) & (c < (o.shift(2) + c.shift(2)) / 2)
    result["evening_star"] = (first_bullish & small_middle & third_bearish).astype(int) * -1

    # Three White Soldiers (bullish continuation)
    result["three_white_soldiers"] = (
        (c > o) & (c.shift(1) > o.shift(1)) & (c.shift(2) > o.shift(2)) &
        (c > c.shift(1)) & (c.shift(1) > c.shift(2)) &
        (body > avg_body * 0.5)
    ).astype(int)

    # Three Black Crows (bearish continuation)
    result["three_black_crows"] = (
        (c < o) & (c.shift(1) < o.shift(1)) & (c.shift(2) < o.shift(2)) &
        (c < c.shift(1)) & (c.shift(1) < c.shift(2)) &
        (body > avg_body * 0.5)
    ).astype(int) * -1

    return result


def get_active_patterns(df: pd.DataFrame, lookback: int = 1) -> list[dict]:
    """Get patterns detected in the last N candles.

    Returns list of {pattern, signal, candle_index} dicts.
    """
    pattern_cols = [
        "doji", "hammer", "inverted_hammer", "shooting_star", "marubozu",
        "bullish_engulfing", "bearish_engulfing", "tweezer_bottom", "tweezer_top",
        "morning_star", "evening_star", "three_white_soldiers", "three_black_crows",
    ]

    if df.empty:
        return []

    # Ensure patterns are computed
    existing = set(df.columns)
    if not any(p in existing for p in pattern_cols):
        df = detect_patterns(df)

    active = []
    for col in pattern_cols:
        if col not in df.columns:
            continue
        recent = df[col].iloc[-lookback:]
        for idx, val in recent.items():
            if val != 0:
                active.append({
                    "pattern": col,
                    "signal": "BULLISH" if val > 0 else "BEARISH",
                    "strength": abs(val),
                    "timestamp": str(idx),
                })
    return active


def compute_support_resistance(df: pd.DataFrame, window: int = 20) -> dict[str, list[float]]:
    """Identify key support and resistance levels from price action."""
    if df.empty or len(df) < window:
        return {"support": [], "resistance": []}

    highs = df["high"].rolling(window=window, center=True).max()
    lows = df["low"].rolling(window=window, center=True).min()

    # Find pivot highs (resistance) and pivot lows (support)
    resistance_levels = []
    support_levels = []

    for i in range(window, len(df) - window):
        if df["high"].iloc[i] == highs.iloc[i]:
            resistance_levels.append(df["high"].iloc[i])
        if df["low"].iloc[i] == lows.iloc[i]:
            support_levels.append(df["low"].iloc[i])

    # Deduplicate close levels (within 0.5% range)
    resistance_levels = _dedupe_levels(resistance_levels)
    support_levels = _dedupe_levels(support_levels)

    return {
        "support": sorted(support_levels)[-5:],  # Top 5 nearest
        "resistance": sorted(resistance_levels)[:5],
    }


def _dedupe_levels(levels: list[float], tolerance_pct: float = 0.5) -> list[float]:
    """Merge price levels that are within tolerance_pct of each other."""
    if not levels:
        return []
    sorted_levels = sorted(levels)
    merged = [sorted_levels[0]]
    for level in sorted_levels[1:]:
        if abs(level - merged[-1]) / merged[-1] * 100 > tolerance_pct:
            merged.append(level)
        else:
            merged[-1] = (merged[-1] + level) / 2  # Average
    return merged
