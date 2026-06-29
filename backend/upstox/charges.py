"""Upstox charges/brokerage calculator."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import upstox_client

from backend.upstox.auth import get_upstox_auth

logger = logging.getLogger(__name__)


@dataclass
class BrokerageBreakdown:
    total: float
    brokerage: float
    gst: float
    stt: float
    stamp_duty: float
    transaction_charges: float
    clearing_charges: float
    ipft: float
    sebi_turnover: float
    dp_min_expense: float

    @property
    def total_all_in(self) -> float:
        return self.total + self.dp_min_expense


class ChargesClient:
    """Pre-calculate brokerage and charges before placing orders."""

    def get_brokerage(
        self,
        instrument_token: str,
        quantity: int,
        price: float,
        transaction_type: str,  # BUY or SELL
        product: str = "I",  # I = intraday, D = delivery
    ) -> BrokerageBreakdown:
        """Calculate brokerage for a proposed order.

        Returns detailed breakdown of all charges including STT, GST,
        stamp duty, transaction charges, etc.
        """
        auth = get_upstox_auth()
        api = upstox_client.ChargeApi(auth.get_api_client())
        try:
            resp = api.get_brokerage(
                instrument_token=instrument_token,
                quantity=quantity,
                product=product,
                transaction_type=transaction_type,
                price=price,
            )
            data = resp.data if resp.data else {}
            charges = getattr(data, "charges", {}) if hasattr(data, "charges") else data.get("charges", {})

            taxes = getattr(charges, "taxes", {}) if hasattr(charges, "taxes") else charges.get("taxes", {})
            other = getattr(charges, "other_charges", {}) if hasattr(charges, "other_charges") else charges.get("other_charges", {})
            dp = getattr(charges, "dp_plan", {}) if hasattr(charges, "dp_plan") else charges.get("dp_plan", {})

            def _f(obj: object, attr: str) -> float:
                val = getattr(obj, attr, 0) if hasattr(obj, attr) else (obj.get(attr, 0) if isinstance(obj, dict) else 0)
                return float(val or 0)

            return BrokerageBreakdown(
                total=_f(charges, "total"),
                brokerage=_f(charges, "brokerage"),
                gst=_f(taxes, "gst"),
                stt=_f(taxes, "stt"),
                stamp_duty=_f(taxes, "stamp_duty"),
                transaction_charges=_f(other, "transaction"),
                clearing_charges=_f(other, "clearing"),
                ipft=_f(other, "ipft"),
                sebi_turnover=_f(other, "sebi_turnover"),
                dp_min_expense=_f(dp, "min_expense"),
            )
        except Exception:
            logger.exception("Failed to calculate brokerage")
            return BrokerageBreakdown(0, 0, 0, 0, 0, 0, 0, 0, 0, 0)

    def estimate_round_trip_charges(
        self,
        instrument_token: str,
        quantity: int,
        buy_price: float,
        sell_price: float,
        product: str = "I",
    ) -> tuple[float, float]:
        """Estimate total charges for a complete buy+sell round trip.

        Returns (total_charges, net_profit_after_charges).
        """
        buy_charges = self.get_brokerage(instrument_token, quantity, buy_price, "BUY", product)
        sell_charges = self.get_brokerage(instrument_token, quantity, sell_price, "SELL", product)
        total_charges = buy_charges.total + sell_charges.total
        gross_profit = (sell_price - buy_price) * quantity
        net_profit = gross_profit - total_charges
        return total_charges, net_profit


_charges: ChargesClient | None = None


def get_charges_client() -> ChargesClient:
    global _charges
    if _charges is None:
        _charges = ChargesClient()
    return _charges
