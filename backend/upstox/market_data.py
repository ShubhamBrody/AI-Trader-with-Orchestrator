"""Live market data streaming via Upstox MarketDataStreamerV3 WebSocket."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

import pandas as pd
import upstox_client

from backend.core.config import get_config
from backend.core.events import get_event_bus, CH_DASHBOARD
from backend.upstox.auth import get_upstox_auth

logger = logging.getLogger(__name__)


def _is_auth_error(exc: Exception) -> bool:
    from upstox_client.rest import ApiException
    return isinstance(exc, ApiException) and exc.status == 401

# Maximum candles to keep in-memory per instrument
MAX_CANDLE_BUFFER = 500


@dataclass
class Candle:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int
    oi: int = 0  # Open interest (for F&O)

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "oi": self.oi,
        }


@dataclass
class TickData:
    instrument_token: str
    ltp: float
    timestamp: datetime
    volume: int = 0
    oi: int = 0
    bid_price: float = 0.0
    ask_price: float = 0.0
    bid_qty: int = 0
    ask_qty: int = 0
    # Candle data from "full" mode
    candle_1min: Candle | None = None
    candle_30min: Candle | None = None
    day_candle: Candle | None = None
    raw: dict[str, Any] = field(default_factory=dict)


# Type for callbacks
OnTickCallback = Callable[[TickData], None]
OnCandleCallback = Callable[[str, Candle], None]


class MarketDataManager:
    """Manages live market data streaming and candle buffering."""

    def __init__(self) -> None:
        self._streamer: upstox_client.MarketDataStreamerV3 | None = None
        self._subscribed_keys: set[str] = set()
        self._candle_buffers: dict[str, list[Candle]] = {}
        self._latest_ticks: dict[str, TickData] = {}
        self._on_tick_callbacks: list[OnTickCallback] = []
        self._on_candle_callbacks: list[OnCandleCallback] = []
        self._connected = False

    def on_tick(self, callback: OnTickCallback) -> None:
        self._on_tick_callbacks.append(callback)

    def on_candle(self, callback: OnCandleCallback) -> None:
        self._on_candle_callbacks.append(callback)

    def connect(self, instrument_keys: list[str], mode: str = "full") -> None:
        """Connect to Upstox market data WebSocket."""
        auth = get_upstox_auth()
        configuration = auth.get_configuration()
        api_client = upstox_client.ApiClient(configuration)

        self._streamer = upstox_client.MarketDataStreamerV3(
            api_client, instrument_keys, mode
        )
        self._subscribed_keys = set(instrument_keys)

        # Initialize candle buffers
        for key in instrument_keys:
            self._candle_buffers.setdefault(key, [])

        self._streamer.on("open", self._on_open)
        self._streamer.on("message", self._on_message)
        self._streamer.on("error", self._on_error)
        self._streamer.on("close", self._on_close)
        self._streamer.on("reconnecting", self._on_reconnecting)

        # Enable auto-reconnect: retry every 5 seconds, up to 50 times
        self._streamer.auto_reconnect(True, 5, 50)

        self._streamer.connect()
        logger.info("MarketDataStreamer connecting for %d instruments in '%s' mode",
                     len(instrument_keys), mode)

    def subscribe(self, instrument_keys: list[str], mode: str = "full") -> None:
        """Subscribe to additional instruments on an active connection."""
        if self._streamer and self._connected:
            new_keys = [k for k in instrument_keys if k not in self._subscribed_keys]
            if new_keys:
                self._streamer.subscribe(new_keys, mode)
                self._subscribed_keys.update(new_keys)
                for key in new_keys:
                    self._candle_buffers.setdefault(key, [])
                logger.info("Subscribed to %d new instruments", len(new_keys))

    def unsubscribe(self, instrument_keys: list[str]) -> None:
        if self._streamer and self._connected:
            self._streamer.unsubscribe(instrument_keys)
            self._subscribed_keys -= set(instrument_keys)

    def disconnect(self) -> None:
        if self._streamer:
            self._streamer.disconnect()
            self._connected = False
            logger.info("MarketDataStreamer disconnected")

    def get_latest_tick(self, instrument_key: str) -> TickData | None:
        return self._latest_ticks.get(instrument_key)

    def get_candle_df(self, instrument_key: str) -> pd.DataFrame:
        """Get buffered candles as a pandas DataFrame for technical analysis."""
        candles = self._candle_buffers.get(instrument_key, [])
        if not candles:
            return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume", "oi"])
        data = [c.to_dict() for c in candles]
        df = pd.DataFrame(data)
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        df.set_index("timestamp", inplace=True)
        return df

    def get_latest_candles(self, instrument_key: str, n: int = 50) -> list[Candle]:
        candles = self._candle_buffers.get(instrument_key, [])
        return candles[-n:]

    # ── WebSocket callbacks ────────────────────────────────

    def _on_open(self) -> None:
        self._connected = True
        logger.info("MarketDataStreamer connected")

    def _on_message(self, message: Any) -> None:
        try:
            tick = self._parse_tick(message)
            if tick is None:
                return

            self._latest_ticks[tick.instrument_token] = tick

            # Buffer 1-min candle if present
            if tick.candle_1min:
                buf = self._candle_buffers.setdefault(tick.instrument_token, [])
                # Avoid duplicates by checking timestamp
                if not buf or buf[-1].timestamp != tick.candle_1min.timestamp:
                    buf.append(tick.candle_1min)
                    if len(buf) > MAX_CANDLE_BUFFER:
                        buf.pop(0)
                    # Trigger candle callbacks
                    for cb in self._on_candle_callbacks:
                        try:
                            cb(tick.instrument_token, tick.candle_1min)
                        except Exception:
                            logger.exception("Error in candle callback")

            # Trigger tick callbacks
            for cb in self._on_tick_callbacks:
                try:
                    cb(tick)
                except Exception:
                    logger.exception("Error in tick callback")

        except Exception:
            logger.exception("Error processing market data message")

    def _on_error(self, error: Any) -> None:
        logger.error("MarketDataStreamer error: %s", error)

    def _on_close(self) -> None:
        self._connected = False
        logger.warning("MarketDataStreamer connection closed")

    def _on_reconnecting(self) -> None:
        logger.info("MarketDataStreamer reconnecting...")

    # ── Parsing ────────────────────────────────────────────

    def _parse_tick(self, message: Any) -> TickData | None:
        """Parse a WebSocket message into a TickData object.

        The message from MarketDataStreamerV3 in 'full' mode contains:
        - feeds: dict mapping instrument_key to feed data
        - Each feed has: ff (full feed) with ltpc, marketOHLC, depth etc.
        """
        if message is None:
            return None

        # The SDK may return different formats; handle both dict and object
        if isinstance(message, str):
            try:
                message = json.loads(message)
            except json.JSONDecodeError:
                return None

        # MarketDataStreamerV3 returns a decoded protobuf object
        # We need to handle the SDK's data structure
        feeds = getattr(message, "feeds", None) or (message.get("feeds") if isinstance(message, dict) else None)
        if not feeds:
            return None

        # Process each feed (usually one per message in real-time)
        feed_items = feeds.items() if isinstance(feeds, dict) else [(k, getattr(feeds, k)) for k in dir(feeds) if not k.startswith("_")]

        for instrument_key, feed_data in feed_items:
            ff = getattr(feed_data, "ff", None) or (feed_data.get("ff") if isinstance(feed_data, dict) else None)
            if not ff:
                continue

            # LTPC (Last Trade Price Close)
            ltpc = getattr(ff, "ltpc", None) or (ff.get("ltpc") if isinstance(ff, dict) else None)
            ltp = 0.0
            if ltpc:
                ltp = float(getattr(ltpc, "ltp", 0) or (ltpc.get("ltp", 0) if isinstance(ltpc, dict) else 0))

            # Volume & OI
            vol = int(getattr(ff, "v", 0) or 0)
            oi = int(getattr(ff, "oi", 0) or 0)

            # Parse OHLC candles from marketOHLC
            candle_1min = None
            candle_30min = None
            day_candle = None

            market_ohlc = getattr(ff, "market_ohlc", None) or (ff.get("marketOHLC") if isinstance(ff, dict) else None)
            if market_ohlc:
                ohlc_list = getattr(market_ohlc, "ohlc", []) or (market_ohlc.get("ohlc", []) if isinstance(market_ohlc, dict) else [])
                for ohlc_item in (ohlc_list if isinstance(ohlc_list, list) else []):
                    interval = getattr(ohlc_item, "interval", "") or (ohlc_item.get("interval", "") if isinstance(ohlc_item, dict) else "")
                    candle = self._parse_ohlc(ohlc_item)
                    if candle:
                        if interval == "1minute" or interval == "I1":
                            candle_1min = candle
                        elif interval == "30minute" or interval == "I30":
                            candle_30min = candle
                        elif interval == "1d" or interval == "1day":
                            day_candle = candle

            # Depth (bid/ask)
            bid_price = ask_price = 0.0
            bid_qty = ask_qty = 0
            depth = getattr(ff, "depth", None) or (ff.get("depth") if isinstance(ff, dict) else None)
            if depth:
                buy_list = getattr(depth, "buy", []) or (depth.get("buy", []) if isinstance(depth, dict) else [])
                sell_list = getattr(depth, "sell", []) or (depth.get("sell", []) if isinstance(depth, dict) else [])
                if buy_list and len(buy_list) > 0:
                    top_bid = buy_list[0]
                    bid_price = float(getattr(top_bid, "price", 0) or (top_bid.get("price", 0) if isinstance(top_bid, dict) else 0))
                    bid_qty = int(getattr(top_bid, "quantity", 0) or (top_bid.get("quantity", 0) if isinstance(top_bid, dict) else 0))
                if sell_list and len(sell_list) > 0:
                    top_ask = sell_list[0]
                    ask_price = float(getattr(top_ask, "price", 0) or (top_ask.get("price", 0) if isinstance(top_ask, dict) else 0))
                    ask_qty = int(getattr(top_ask, "quantity", 0) or (top_ask.get("quantity", 0) if isinstance(top_ask, dict) else 0))

            return TickData(
                instrument_token=str(instrument_key),
                ltp=ltp,
                timestamp=datetime.now(),
                volume=vol,
                oi=oi,
                bid_price=bid_price,
                ask_price=ask_price,
                bid_qty=bid_qty,
                ask_qty=ask_qty,
                candle_1min=candle_1min,
                candle_30min=candle_30min,
                day_candle=day_candle,
                raw=message if isinstance(message, dict) else {},
            )
        return None

    def _parse_ohlc(self, ohlc: Any) -> Candle | None:
        try:
            o = float(getattr(ohlc, "open", 0) or (ohlc.get("open", 0) if isinstance(ohlc, dict) else 0))
            h = float(getattr(ohlc, "high", 0) or (ohlc.get("high", 0) if isinstance(ohlc, dict) else 0))
            l = float(getattr(ohlc, "low", 0) or (ohlc.get("low", 0) if isinstance(ohlc, dict) else 0))
            c = float(getattr(ohlc, "close", 0) or (ohlc.get("close", 0) if isinstance(ohlc, dict) else 0))
            v = int(getattr(ohlc, "volume", 0) or (ohlc.get("volume", 0) if isinstance(ohlc, dict) else 0))
            ts_raw = getattr(ohlc, "ts", None) or (ohlc.get("ts") if isinstance(ohlc, dict) else None)
            ts = datetime.now()
            if ts_raw:
                if isinstance(ts_raw, str):
                    ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                elif isinstance(ts_raw, (int, float)):
                    ts = datetime.fromtimestamp(ts_raw / 1000 if ts_raw > 1e12 else ts_raw)
            if o == 0 and h == 0 and l == 0 and c == 0:
                return None
            return Candle(timestamp=ts, open=o, high=h, low=l, close=c, volume=v)
        except Exception:
            return None


class HistoricalDataClient:
    """Fetch historical and intraday candle data from Upstox."""

    # Map legacy interval strings to (unit, interval_int) for V3 API
    # V3 API units must be plural: minutes, hours, days, weeks, months
    # See https://upstox.com/developer/api-documentation/v3/get-historical-candle-data
    _INTERVAL_MAP = {
        "1minute": ("minutes", 1),
        "5minute": ("minutes", 5),
        "10minute": ("minutes", 10),
        "15minute": ("minutes", 15),
        "30minute": ("minutes", 30),
        "60minute": ("minutes", 60),
        "1hour": ("hours", 1),
        "2hour": ("hours", 2),
        "3hour": ("hours", 3),
        "4hour": ("hours", 4),
        "day": ("days", 1),
        "week": ("weeks", 1),
        "month": ("months", 1),
    }

    def _parse_interval(self, interval: str) -> tuple[str, int]:
        """Convert interval string to (unit, interval_int) for V3 API.

        Valid V3 units: minutes (1-300), hours (1-5), days (1), weeks (1), months (1).
        """
        if interval in self._INTERVAL_MAP:
            return self._INTERVAL_MAP[interval]
        # Fallback: try to parse e.g. "15minute" generically
        import re
        m = re.match(r"^(\d+)(minute|hour|day|week|month)s?$", interval)
        if m:
            num = int(m.group(1))
            unit = m.group(2) + "s"  # pluralise
            return unit, num
        return interval, 1

    def get_historical_candles(
        self,
        instrument_key: str,
        interval: str = "day",  # 1minute, 30minute, day, week, month
        to_date: str = "",
        from_date: str = "",
    ) -> pd.DataFrame:
        """Fetch historical candle data.

        Returns DataFrame with columns: timestamp, open, high, low, close, volume, oi
        """
        auth = get_upstox_auth()
        api = upstox_client.HistoryV3Api(auth.get_api_client())
        try:
            unit, interval_int = self._parse_interval(interval)
            if from_date:
                # SDK uses a separate method when from_date is specified
                resp = api.get_historical_candle_data1(
                    instrument_key=instrument_key,
                    unit=unit,
                    interval=interval_int,
                    to_date=to_date,
                    from_date=from_date,
                )
            else:
                resp = api.get_historical_candle_data(
                    instrument_key=instrument_key,
                    unit=unit,
                    interval=interval_int,
                    to_date=to_date,
                )
            candles_raw = resp.data.candles if resp.data and hasattr(resp.data, "candles") else []
            if not candles_raw:
                return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume", "oi"])

            rows = []
            for c in candles_raw:
                # Each candle is [timestamp, open, high, low, close, volume, oi]
                if isinstance(c, (list, tuple)) and len(c) >= 6:
                    rows.append({
                        "timestamp": c[0],
                        "open": float(c[1]),
                        "high": float(c[2]),
                        "low": float(c[3]),
                        "close": float(c[4]),
                        "volume": int(c[5]),
                        "oi": int(c[6]) if len(c) > 6 else 0,
                    })

            df = pd.DataFrame(rows)
            if not df.empty:
                df["timestamp"] = pd.to_datetime(df["timestamp"])
                df.sort_values("timestamp", inplace=True)
                df.set_index("timestamp", inplace=True)
            return df
        except Exception as exc:
            if _is_auth_error(exc):
                logger.warning("Historical candles for %s: token rejected (401). Re-authenticate.", instrument_key)
            else:
                logger.exception("Failed to fetch historical candles for %s", instrument_key)
            return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume", "oi"])

    def get_intraday_candles(
        self,
        instrument_key: str,
        interval: str = "1minute",
    ) -> pd.DataFrame:
        """Fetch today's intraday candle data."""
        auth = get_upstox_auth()
        api = upstox_client.HistoryV3Api(auth.get_api_client())
        try:
            unit, interval_int = self._parse_interval(interval)
            resp = api.get_intra_day_candle_data(
                instrument_key=instrument_key,
                unit=unit,
                interval=interval_int,
            )
            candles_raw = resp.data.candles if resp.data and hasattr(resp.data, "candles") else []
            rows = []
            for c in candles_raw:
                if isinstance(c, (list, tuple)) and len(c) >= 6:
                    rows.append({
                        "timestamp": c[0],
                        "open": float(c[1]),
                        "high": float(c[2]),
                        "low": float(c[3]),
                        "close": float(c[4]),
                        "volume": int(c[5]),
                        "oi": int(c[6]) if len(c) > 6 else 0,
                    })
            df = pd.DataFrame(rows)
            if not df.empty:
                df["timestamp"] = pd.to_datetime(df["timestamp"])
                df.sort_values("timestamp", inplace=True)
                df.set_index("timestamp", inplace=True)
            return df
        except Exception as exc:
            if _is_auth_error(exc):
                logger.warning("Intraday candles for %s: token rejected (401). Re-authenticate.", instrument_key)
            else:
                logger.exception("Failed to fetch intraday candles for %s", instrument_key)
            return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume", "oi"])


_market_data: MarketDataManager | None = None
_historical: HistoricalDataClient | None = None


def get_market_data_manager() -> MarketDataManager:
    global _market_data
    if _market_data is None:
        _market_data = MarketDataManager()
    return _market_data


def get_historical_client() -> HistoricalDataClient:
    global _historical
    if _historical is None:
        _historical = HistoricalDataClient()
    return _historical
