"""Technical indicators computed on OHLCV DataFrames using pandas-ta."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


def compute_rsi(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Relative Strength Index."""
    try:
        import pandas_ta as ta
        return ta.rsi(df["close"], length=period)
    except ImportError:
        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0.0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0.0)).rolling(window=period).mean()
        rs = gain / loss.replace(0, np.nan)
        return 100 - (100 / (1 + rs))


def compute_macd(
    df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9
) -> pd.DataFrame:
    """MACD line, signal line, and histogram."""
    try:
        import pandas_ta as ta
        macd = ta.macd(df["close"], fast=fast, slow=slow, signal=signal)
        if macd is not None:
            macd.columns = ["macd", "histogram", "signal"]
            return macd
    except ImportError:
        pass
    ema_fast = df["close"].ewm(span=fast, adjust=False).mean()
    ema_slow = df["close"].ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return pd.DataFrame({"macd": macd_line, "signal": signal_line, "histogram": histogram})


def compute_ema(df: pd.DataFrame, period: int = 21) -> pd.Series:
    """Exponential Moving Average."""
    return df["close"].ewm(span=period, adjust=False).mean()


def compute_vwap(df: pd.DataFrame) -> pd.Series:
    """Volume Weighted Average Price (intraday)."""
    typical_price = (df["high"] + df["low"] + df["close"]) / 3
    cum_tp_vol = (typical_price * df["volume"]).cumsum()
    cum_vol = df["volume"].cumsum()
    return cum_tp_vol / cum_vol.replace(0, np.nan)


def compute_bollinger_bands(
    df: pd.DataFrame, period: int = 20, std_dev: float = 2.0
) -> pd.DataFrame:
    """Bollinger Bands (upper, middle, lower)."""
    middle = df["close"].rolling(window=period).mean()
    std = df["close"].rolling(window=period).std()
    upper = middle + (std_dev * std)
    lower = middle - (std_dev * std)
    return pd.DataFrame({"bb_upper": upper, "bb_middle": middle, "bb_lower": lower})


def compute_supertrend(
    df: pd.DataFrame, period: int = 10, multiplier: float = 3.0
) -> pd.DataFrame:
    """Supertrend indicator."""
    try:
        import pandas_ta as ta
        st = ta.supertrend(df["high"], df["low"], df["close"], length=period, multiplier=multiplier)
        if st is not None:
            cols = st.columns.tolist()
            result = pd.DataFrame({
                "supertrend": st.iloc[:, 0],
                "direction": st.iloc[:, 1],
            })
            return result
    except ImportError:
        pass

    hl2 = (df["high"] + df["low"]) / 2
    atr = compute_atr(df, period)
    upper_band = hl2 + (multiplier * atr)
    lower_band = hl2 - (multiplier * atr)

    supertrend = pd.Series(index=df.index, dtype=float)
    direction = pd.Series(index=df.index, dtype=float)

    for i in range(period, len(df)):
        if df["close"].iloc[i] > upper_band.iloc[i - 1]:
            supertrend.iloc[i] = lower_band.iloc[i]
            direction.iloc[i] = 1  # Bullish
        elif df["close"].iloc[i] < lower_band.iloc[i - 1]:
            supertrend.iloc[i] = upper_band.iloc[i]
            direction.iloc[i] = -1  # Bearish
        else:
            if not np.isnan(supertrend.iloc[i - 1]):
                supertrend.iloc[i] = supertrend.iloc[i - 1]
                direction.iloc[i] = direction.iloc[i - 1]

    return pd.DataFrame({"supertrend": supertrend, "direction": direction})


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average True Range."""
    high_low = df["high"] - df["low"]
    high_prev_close = (df["high"] - df["close"].shift(1)).abs()
    low_prev_close = (df["low"] - df["close"].shift(1)).abs()
    true_range = pd.concat([high_low, high_prev_close, low_prev_close], axis=1).max(axis=1)
    return true_range.rolling(window=period).mean()


def compute_volume_profile(df: pd.DataFrame, period: int = 20) -> pd.DataFrame:
    """Volume profile: average volume and relative volume."""
    avg_vol = df["volume"].rolling(window=period).mean()
    rel_vol = df["volume"] / avg_vol.replace(0, np.nan)
    return pd.DataFrame({"avg_volume": avg_vol, "relative_volume": rel_vol})


def compute_volume_spike(df: pd.DataFrame, lookback: int = 10, threshold: float = 1.5) -> pd.Series:
    """Detect volume spikes: current volume vs average of last N candles.

    Returns a Series with the volume ratio (>1.5 = spike).
    """
    avg_vol = df["volume"].rolling(window=lookback).mean().shift(1)
    return df["volume"] / avg_vol.replace(0, np.nan)


def compute_opening_range(
    df: pd.DataFrame, minutes: int = 30
) -> dict[str, float]:
    """Compute the Opening Range (OR) — the high and low of the first N minutes.

    Expects an intraday DataFrame with a datetime index (1-min candles).
    Returns {"or_high": float, "or_low": float, "or_mid": float}.
    """
    if df.empty:
        return {"or_high": 0.0, "or_low": 0.0, "or_mid": 0.0}

    idx = df.index
    if hasattr(idx, "hour"):
        # DatetimeIndex
        day_start = idx[0]
    else:
        day_start = idx[0]

    # Take first N rows (1-min candles → N minutes)
    opening = df.iloc[:minutes]
    if opening.empty:
        return {"or_high": 0.0, "or_low": 0.0, "or_mid": 0.0}

    or_high = float(opening["high"].max())
    or_low = float(opening["low"].min())
    return {"or_high": or_high, "or_low": or_low, "or_mid": (or_high + or_low) / 2}


def compute_swing_levels(
    df: pd.DataFrame, lookback: int = 20
) -> dict[str, float]:
    """Find the most recent swing high and swing low.

    A swing low is a candle whose low is lower than the N candles on either side.
    Returns {"swing_high": float, "swing_low": float}.
    """
    highs = df["high"].values
    lows = df["low"].values
    n = len(df)
    swing_high = float(df["high"].tail(lookback).max())
    swing_low = float(df["low"].tail(lookback).min())

    # More precise: find the most recent local extremes
    window = min(5, lookback // 4) or 2
    for i in range(n - window - 1, max(n - lookback, window) - 1, -1):
        if all(lows[i] <= lows[i - j] for j in range(1, window + 1)) and \
           all(lows[i] <= lows[i + j] for j in range(1, min(window + 1, n - i))):
            swing_low = float(lows[i])
            break

    for i in range(n - window - 1, max(n - lookback, window) - 1, -1):
        if all(highs[i] >= highs[i - j] for j in range(1, window + 1)) and \
           all(highs[i] >= highs[i + j] for j in range(1, min(window + 1, n - i))):
            swing_high = float(highs[i])
            break

    return {"swing_high": swing_high, "swing_low": swing_low}


def compute_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Compute all standard indicators and merge into the DataFrame.

    Returns the original DataFrame with additional indicator columns.
    """
    if df.empty or len(df) < 30:
        return df

    result = df.copy()

    # RSI
    result["rsi"] = compute_rsi(df, 14)

    # MACD
    macd = compute_macd(df)
    result["macd"] = macd["macd"]
    result["macd_signal"] = macd["signal"]
    result["macd_histogram"] = macd["histogram"]

    # EMAs
    result["ema_9"] = compute_ema(df, 9)
    result["ema_20"] = compute_ema(df, 20)
    result["ema_21"] = compute_ema(df, 21)
    result["ema_50"] = compute_ema(df, 50)

    # VWAP
    result["vwap"] = compute_vwap(df)

    # Bollinger Bands
    bb = compute_bollinger_bands(df)
    result["bb_upper"] = bb["bb_upper"]
    result["bb_middle"] = bb["bb_middle"]
    result["bb_lower"] = bb["bb_lower"]

    # Supertrend
    st = compute_supertrend(df)
    result["supertrend"] = st["supertrend"]
    result["supertrend_dir"] = st["direction"]

    # ATR
    result["atr"] = compute_atr(df, 14)

    # Volume profile
    vp = compute_volume_profile(df)
    result["avg_volume"] = vp["avg_volume"]
    result["relative_volume"] = vp["relative_volume"]

    # Volume spike (current vs avg of last 10 candles)
    result["volume_spike_ratio"] = compute_volume_spike(df, lookback=10)

    return result
