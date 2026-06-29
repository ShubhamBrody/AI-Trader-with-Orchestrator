"""Instrument key resolution and caching for Upstox trading."""

from __future__ import annotations

import logging
from functools import lru_cache

import upstox_client

from backend.upstox.auth import get_upstox_auth

logger = logging.getLogger(__name__)

# Common exchange segments
NSE_EQ = "NSE_EQ"
NSE_FO = "NSE_FO"
BSE_EQ = "BSE_EQ"
NSE_INDEX = "NSE_INDEX"

# Well-known index keys
NIFTY_50 = "NSE_INDEX|Nifty 50"
BANK_NIFTY = "NSE_INDEX|Nifty Bank"


class InstrumentResolver:
    """Resolves stock symbols to Upstox instrument_token keys."""

    def __init__(self) -> None:
        self._cache: dict[str, str] = {}

    def equity_key(self, isin_or_symbol: str, exchange: str = NSE_EQ) -> str:
        """Build instrument key for equity.

        Upstox equity keys are formatted as: NSE_EQ|INE002A01018
        The ISIN is the unique identifier for Indian equities.
        """
        if "|" in isin_or_symbol:
            return isin_or_symbol  # Already a full key
        return f"{exchange}|{isin_or_symbol}"

    def fo_key(self, instrument_key: str) -> str:
        """Build F&O instrument key. F&O uses numeric keys: NSE_FO|35271."""
        if "|" in instrument_key:
            return instrument_key
        return f"{NSE_FO}|{instrument_key}"

    def get_option_contracts(self, instrument_key: str, expiry_date: str | None = None) -> list[dict]:
        """Fetch available option contracts for an instrument."""
        auth = get_upstox_auth()
        api = upstox_client.OptionsApi(auth.get_api_client())
        try:
            resp = api.get_option_contracts(instrument_key)
            contracts = resp.data if resp.data else []
            if expiry_date:
                contracts = [c for c in contracts if getattr(c, "expiry", "") == expiry_date]
            return contracts
        except Exception:
            logger.exception("Failed to fetch option contracts for %s", instrument_key)
            return []

    def get_option_chain(self, instrument_key: str, expiry_date: str) -> dict:
        """Fetch put-call option chain for an instrument."""
        auth = get_upstox_auth()
        api = upstox_client.OptionsApi(auth.get_api_client())
        try:
            resp = api.get_put_call_option_chain(instrument_key, expiry_date)
            return resp.data if resp.data else {}
        except Exception:
            logger.exception("Failed to fetch option chain for %s", instrument_key)
            return {}


_resolver: InstrumentResolver | None = None


def get_instrument_resolver() -> InstrumentResolver:
    global _resolver
    if _resolver is None:
        _resolver = InstrumentResolver()
    return _resolver
