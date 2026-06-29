"""Pre-market stock screener for the Scout agent."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from backend.upstox.market_data import get_historical_client
from backend.upstox.instruments import NIFTY_50, BANK_NIFTY

logger = logging.getLogger(__name__)

# Top Nifty 50 stocks by weight — ISINs for instrument keys
# These are the most liquid NSE stocks suitable for intraday
NIFTY50_UNIVERSE = [
    ("RELIANCE", "NSE_EQ|INE002A01018"),
    ("TCS", "NSE_EQ|INE467B01029"),
    ("HDFCBANK", "NSE_EQ|INE040A01034"),
    ("INFY", "NSE_EQ|INE009A01021"),
    ("ICICIBANK", "NSE_EQ|INE090A01021"),
    ("HINDUNILVR", "NSE_EQ|INE030A01027"),
    ("ITC", "NSE_EQ|INE154A01025"),
    ("SBIN", "NSE_EQ|INE062A01020"),
    ("BHARTIARTL", "NSE_EQ|INE397D01024"),
    ("KOTAKBANK", "NSE_EQ|INE237A01028"),
    ("LT", "NSE_EQ|INE018A01030"),
    ("AXISBANK", "NSE_EQ|INE238A01034"),
    ("BAJFINANCE", "NSE_EQ|INE296A01024"),
    ("ASIANPAINT", "NSE_EQ|INE021A01026"),
    ("MARUTI", "NSE_EQ|INE585B01010"),
    ("TITAN", "NSE_EQ|INE280A01028"),
    ("SUNPHARMA", "NSE_EQ|INE044A01036"),
    ("TATAMOTORS", "NSE_EQ|INE155A01022"),
    ("WIPRO", "NSE_EQ|INE075A01022"),
    ("ULTRACEMCO", "NSE_EQ|INE481G01011"),
    ("POWERGRID", "NSE_EQ|INE752E01010"),
    ("NTPC", "NSE_EQ|INE733E01010"),
    ("TATASTEEL", "NSE_EQ|INE081A01020"),
    ("ADANIENT", "NSE_EQ|INE423A01024"),
    ("HCLTECH", "NSE_EQ|INE860A01027"),
    ("BAJAJFINSV", "NSE_EQ|INE918I01026"),
    ("TECHM", "NSE_EQ|INE669C01036"),
    ("ONGC", "NSE_EQ|INE213A01029"),
    ("COALINDIA", "NSE_EQ|INE522F01014"),
    ("JSWSTEEL", "NSE_EQ|INE019A01038"),
]

BANKNIFTY_UNIVERSE = [
    ("HDFCBANK", "NSE_EQ|INE040A01034"),
    ("ICICIBANK", "NSE_EQ|INE090A01021"),
    ("KOTAKBANK", "NSE_EQ|INE237A01028"),
    ("AXISBANK", "NSE_EQ|INE238A01034"),
    ("SBIN", "NSE_EQ|INE062A01020"),
    ("INDUSINDBK", "NSE_EQ|INE095A01012"),
    ("BANDHANBNK", "NSE_EQ|INE545U01014"),
    ("FEDERALBNK", "NSE_EQ|INE171A01029"),
    ("IDFCFIRSTB", "NSE_EQ|INE092T01019"),
    ("PNB", "NSE_EQ|INE160A01022"),
]


@dataclass
class ScreenerResult:
    symbol: str
    instrument_token: str
    prev_close: float
    avg_volume_20d: float
    atr_pct: float  # ATR as % of price (volatility)
    delivery_pct: float
    gap_pct: float  # Pre-market gap
    rsi_daily: float
    near_52w_high: bool
    near_52w_low: bool
    score: float  # Composite screening score
    relative_strength: float = 0.0  # vs NIFTY 50 benchmark
    passed_liquidity: bool = False
    passed_volatility: bool = False
    passed_catalyst: bool = False

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "instrument_token": self.instrument_token,
            "prev_close": self.prev_close,
            "avg_volume_20d": self.avg_volume_20d,
            "atr_pct": round(self.atr_pct, 2),
            "delivery_pct": self.delivery_pct,
            "gap_pct": round(self.gap_pct, 2),
            "rsi_daily": round(self.rsi_daily, 1),
            "near_52w_high": self.near_52w_high,
            "near_52w_low": self.near_52w_low,
            "score": round(self.score, 3),
            "relative_strength": round(self.relative_strength, 3),
            "passed_liquidity": self.passed_liquidity,
            "passed_volatility": self.passed_volatility,
            "passed_catalyst": self.passed_catalyst,
        }


class StockScreener:
    """Rules-based pre-market screener — strict mathematical filters only.

    Filter 1: Liquidity  — avg 20-day volume >= 1,000,000 shares
    Filter 2: Volatility — ATR(14) as % of price >= 1.5%
    Filter 3: Catalyst   — gap-up or gap-down > 2% (earnings, news, macro)
    Filter 4: Relative Strength — stock return vs NIFTY50 return over 5 days
    """

    # Hard thresholds
    MIN_AVG_VOLUME = 1_000_000       # Filter 1: minimum daily shares traded
    MIN_ATR_PCT = 1.5                # Filter 2: minimum ATR% for intraday range
    MIN_GAP_PCT = 2.0                # Filter 3: minimum gap to qualify as catalyst
    RELATIVE_STRENGTH_THRESHOLD = 0  # Filter 4: stock must outperform index

    def __init__(self) -> None:
        self._hist = get_historical_client()

    def screen_universe(
        self,
        sectors: list[str] | None = None,
        top_n: int = 5,
    ) -> list[ScreenerResult]:
        """Screen the stock universe through strict mathematical filters.

        Pipeline:
        1. Fetch 90-day daily candles for every stock in the universe
        2. HARD REJECT stocks failing liquidity or volatility filters
        3. Score surviving stocks by catalyst strength + relative strength
        4. Return top N ranked by composite score
        """
        from backend.upstox.auth import get_upstox_auth
        auth = get_upstox_auth()
        if not auth.is_authenticated:
            logger.warning("Screener skipped: Upstox not authenticated.")
            return []

        universe = self._get_universe(sectors)
        results: list[ScreenerResult] = []

        to_date = datetime.now().strftime("%Y-%m-%d")
        from_date = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")

        # Fetch benchmark (NIFTY 50 index) for relative strength
        nifty_return_5d = self._get_benchmark_return(from_date, to_date)

        for symbol, inst_key in universe:
            try:
                result = self._screen_stock(
                    symbol, inst_key, from_date, to_date, nifty_return_5d
                )
                if result:
                    results.append(result)
            except Exception:
                logger.exception("Screener failed for %s", symbol)

        # Sort by composite score descending
        results.sort(key=lambda r: r.score, reverse=True)
        logger.info(
            "Screener: %d/%d stocks passed hard filters, returning top %d",
            len(results), len(universe), min(top_n, len(results)),
        )
        return results[:top_n]

    def _get_benchmark_return(self, from_date: str, to_date: str) -> float:
        """Get NIFTY 50 index 5-day return for relative strength comparison."""
        try:
            nifty_key = "NSE_INDEX|Nifty 50"
            df = self._hist.get_historical_candles(nifty_key, "day", to_date, from_date)
            if df.empty or len(df) < 5:
                return 0.0
            close_now = float(df.iloc[-1]["close"])
            close_5d = float(df.iloc[-6]["close"]) if len(df) >= 6 else float(df.iloc[0]["close"])
            return (close_now - close_5d) / close_5d if close_5d > 0 else 0.0
        except Exception:
            logger.warning("Could not fetch NIFTY50 benchmark data")
            return 0.0

    def _screen_stock(
        self,
        symbol: str,
        inst_key: str,
        from_date: str,
        to_date: str,
        benchmark_return_5d: float,
    ) -> ScreenerResult | None:
        """Apply strict mathematical filters to a single stock.

        Returns None if ANY hard filter fails.
        """
        df = self._hist.get_historical_candles(inst_key, "day", to_date, from_date)
        if df.empty or len(df) < 20:
            return None

        latest = df.iloc[-1]
        prev_close = float(latest["close"])

        from backend.analysis.indicators import compute_atr, compute_rsi
        atr = compute_atr(df, 14)
        atr_val = float(atr.iloc[-1]) if not atr.empty and pd.notna(atr.iloc[-1]) else 0
        atr_pct = (atr_val / prev_close * 100) if prev_close > 0 else 0

        # Average volume (20-day)
        avg_vol = float(df["volume"].tail(20).mean())

        # ── FILTER 1: HIGH LIQUIDITY ─────────────────────────
        passed_liquidity = avg_vol >= self.MIN_AVG_VOLUME
        if not passed_liquidity:
            logger.debug("%s REJECTED: avg vol %.0f < %d", symbol, avg_vol, self.MIN_AVG_VOLUME)
            return None

        # ── FILTER 2: HIGH VOLATILITY ────────────────────────
        passed_volatility = atr_pct >= self.MIN_ATR_PCT
        if not passed_volatility:
            logger.debug("%s REJECTED: ATR%% %.2f < %.1f%%", symbol, atr_pct, self.MIN_ATR_PCT)
            return None

        # RSI
        rsi_series = compute_rsi(df, 14)
        rsi = float(rsi_series.iloc[-1]) if not rsi_series.empty and pd.notna(rsi_series.iloc[-1]) else 50

        # 52-week high/low
        high_52w = float(df["high"].tail(252).max()) if len(df) >= 252 else float(df["high"].max())
        low_52w = float(df["low"].tail(252).min()) if len(df) >= 252 else float(df["low"].min())
        near_high = prev_close >= high_52w * 0.95
        near_low = prev_close <= low_52w * 1.05

        # Gap % (today open vs yesterday close)
        gap_pct = 0.0
        if len(df) >= 2:
            yesterday_close = float(df.iloc[-2]["close"])
            today_open = float(latest["open"])
            if yesterday_close > 0:
                gap_pct = ((today_open - yesterday_close) / yesterday_close) * 100

        # ── FILTER 3: CATALYST DETECTION ─────────────────────
        passed_catalyst = abs(gap_pct) >= self.MIN_GAP_PCT

        # ── FILTER 4: RELATIVE STRENGTH ──────────────────────
        stock_return_5d = 0.0
        if len(df) >= 6:
            close_now = float(df.iloc[-1]["close"])
            close_5d = float(df.iloc[-6]["close"])
            stock_return_5d = (close_now - close_5d) / close_5d if close_5d > 0 else 0.0
        relative_strength = stock_return_5d - benchmark_return_5d

        # ── COMPOSITE SCORE ──────────────────────────────────
        # All stocks here passed liquidity + volatility hard filters.
        # Score by: catalyst strength + relative strength + volatility + RSI extremes
        score = 0.0

        # Volatility contribution (0–0.25)
        score += min(atr_pct / 8, 0.25)

        # Volume above minimum (0–0.15) — reward much higher volume
        score += min((avg_vol / 10_000_000), 0.15)

        # Catalyst strength (0–0.25) — larger gaps = stronger catalyst
        if passed_catalyst:
            score += min(abs(gap_pct) / 10, 0.25)

        # Relative strength (0–0.20) — outperforming the index
        if relative_strength > 0:
            score += min(relative_strength * 5, 0.20)

        # RSI extremes (0–0.10) — momentum at extremes
        if rsi < 30 or rsi > 70:
            score += 0.10
        elif rsi < 40 or rsi > 60:
            score += 0.05

        # 52-week proximity (0.05)
        if near_high or near_low:
            score += 0.05

        return ScreenerResult(
            symbol=symbol,
            instrument_token=inst_key,
            prev_close=prev_close,
            avg_volume_20d=avg_vol,
            atr_pct=atr_pct,
            delivery_pct=0.0,
            gap_pct=gap_pct,
            rsi_daily=rsi,
            near_52w_high=near_high,
            near_52w_low=near_low,
            score=score,
            relative_strength=relative_strength,
            passed_liquidity=passed_liquidity,
            passed_volatility=passed_volatility,
            passed_catalyst=passed_catalyst,
        )

    def _get_universe(self, sectors: list[str] | None) -> list[tuple[str, str]]:
        if not sectors:
            sectors = ["NIFTY50"]

        universe = []
        seen = set()
        for sector in sectors:
            stocks = NIFTY50_UNIVERSE if sector == "NIFTY50" else BANKNIFTY_UNIVERSE
            for sym, key in stocks:
                if sym not in seen:
                    universe.append((sym, key))
                    seen.add(sym)
        return universe
