"""Upstox order management with rate limiting."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import upstox_client

from backend.core.config import get_config
from backend.upstox.auth import get_upstox_auth

logger = logging.getLogger(__name__)


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "SL"
    SL_M = "SL-M"


class ProductType(str, Enum):
    INTRADAY = "I"
    DELIVERY = "D"


class TransactionType(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class Validity(str, Enum):
    DAY = "DAY"
    IOC = "IOC"


@dataclass
class OrderRequest:
    instrument_token: str
    quantity: int
    transaction_type: TransactionType
    order_type: OrderType = OrderType.LIMIT
    product: ProductType = ProductType.INTRADAY
    price: float = 0.0
    trigger_price: float = 0.0
    validity: Validity = Validity.DAY
    disclosed_quantity: int = 0
    is_amo: bool = False
    tag: str = ""


@dataclass
class OrderResponse:
    success: bool
    order_id: str = ""
    message: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class OrderDetail:
    order_id: str
    status: str
    instrument_token: str
    quantity: int
    filled_quantity: int
    price: float
    average_price: float
    transaction_type: str
    product: str
    order_type: str
    trading_symbol: str
    exchange: str


class RateLimiter:
    """Token bucket rate limiter for Upstox order APIs.

    Regular algo: 10 req/sec, 500/min, 2000/30min
    """

    def __init__(self, per_second: int = 10, per_minute: int = 500) -> None:
        self._per_second = per_second
        self._per_minute = per_minute
        self._second_tokens: list[float] = []
        self._minute_tokens: list[float] = []
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.time()
            # Clean old tokens
            self._second_tokens = [t for t in self._second_tokens if now - t < 1.0]
            self._minute_tokens = [t for t in self._minute_tokens if now - t < 60.0]

            # Wait if at limit
            while len(self._second_tokens) >= self._per_second:
                wait = 1.0 - (now - self._second_tokens[0])
                if wait > 0:
                    await asyncio.sleep(wait)
                now = time.time()
                self._second_tokens = [t for t in self._second_tokens if now - t < 1.0]

            while len(self._minute_tokens) >= self._per_minute:
                wait = 60.0 - (now - self._minute_tokens[0])
                if wait > 0:
                    await asyncio.sleep(wait)
                now = time.time()
                self._minute_tokens = [t for t in self._minute_tokens if now - t < 60.0]

            self._second_tokens.append(now)
            self._minute_tokens.append(now)


class OrderClient:
    """Wraps Upstox OrderApiV3 with rate limiting and error handling."""

    def __init__(self) -> None:
        self._rate_limiter = RateLimiter()

    async def place_order(self, req: OrderRequest) -> OrderResponse:
        """Place a single order via Upstox V3 API."""
        await self._rate_limiter.acquire()
        auth = get_upstox_auth()

        try:
            api = upstox_client.OrderApiV3(auth.get_api_client())
            body = upstox_client.PlaceOrderV3Request(
                quantity=req.quantity,
                product=req.product.value,
                validity=req.validity.value,
                price=req.price,
                tag=req.tag or "ai_trader",
                instrument_token=req.instrument_token,
                order_type=req.order_type.value,
                transaction_type=req.transaction_type.value,
                disclosed_quantity=req.disclosed_quantity,
                trigger_price=req.trigger_price,
                is_amo=req.is_amo,
                slice=True,
            )
            resp = api.place_order(body)
            data = resp.data if resp.data else {}
            order_id = getattr(data, "order_id", "") or (data.get("order_id", "") if isinstance(data, dict) else "")
            logger.info("Order placed: %s %s %s qty=%d @ %.2f -> order_id=%s",
                        req.transaction_type.value, req.instrument_token,
                        req.order_type.value, req.quantity, req.price, order_id)
            return OrderResponse(success=True, order_id=order_id, raw={"data": str(data)})
        except Exception as e:
            logger.exception("Order placement failed: %s", e)
            return OrderResponse(success=False, message=str(e))

    async def modify_order(
        self,
        order_id: str,
        quantity: int | None = None,
        price: float | None = None,
        order_type: OrderType | None = None,
        trigger_price: float | None = None,
        validity: Validity | None = None,
    ) -> OrderResponse:
        """Modify an existing open order."""
        await self._rate_limiter.acquire()
        auth = get_upstox_auth()

        try:
            api = upstox_client.OrderApiV3(auth.get_api_client())
            body = upstox_client.ModifyOrderRequest(
                order_id=order_id,
                quantity=quantity,
                price=price,
                order_type=order_type.value if order_type else None,
                trigger_price=trigger_price,
                validity=validity.value if validity else None,
            )
            resp = api.modify_order(body)
            logger.info("Order modified: %s", order_id)
            return OrderResponse(success=True, order_id=order_id)
        except Exception as e:
            logger.exception("Order modify failed: %s", e)
            return OrderResponse(success=False, order_id=order_id, message=str(e))

    async def cancel_order(self, order_id: str) -> OrderResponse:
        """Cancel an open order."""
        await self._rate_limiter.acquire()
        auth = get_upstox_auth()

        try:
            api = upstox_client.OrderApiV3(auth.get_api_client())
            resp = api.cancel_order(order_id)
            logger.info("Order cancelled: %s", order_id)
            return OrderResponse(success=True, order_id=order_id)
        except Exception as e:
            logger.exception("Order cancel failed: %s", e)
            return OrderResponse(success=False, order_id=order_id, message=str(e))

    async def exit_all_positions(self) -> OrderResponse:
        """Emergency: exit all open positions."""
        auth = get_upstox_auth()
        try:
            api = upstox_client.OrderApi(auth.get_api_client())
            resp = api.exit_positions()
            logger.warning("EXIT ALL POSITIONS executed")
            return OrderResponse(success=True, message="All positions exit requested")
        except Exception as e:
            logger.exception("Exit all positions failed: %s", e)
            return OrderResponse(success=False, message=str(e))

    def get_order_book(self) -> list[OrderDetail]:
        """Get all orders for today."""
        auth = get_upstox_auth()
        api = upstox_client.OrderApi(auth.get_api_client())
        try:
            resp = api.get_order_book(api_version="2.0")
            if not resp.data:
                return []
            orders = []
            for o in resp.data:
                orders.append(OrderDetail(
                    order_id=getattr(o, "order_id", ""),
                    status=getattr(o, "status", ""),
                    instrument_token=getattr(o, "instrument_token", ""),
                    quantity=getattr(o, "quantity", 0),
                    filled_quantity=getattr(o, "filled_quantity", 0),
                    price=getattr(o, "price", 0.0),
                    average_price=getattr(o, "average_price", 0.0),
                    transaction_type=getattr(o, "transaction_type", ""),
                    product=getattr(o, "product", ""),
                    order_type=getattr(o, "order_type", ""),
                    trading_symbol=getattr(o, "trading_symbol", ""),
                    exchange=getattr(o, "exchange", ""),
                ))
            return orders
        except Exception:
            logger.exception("Failed to fetch order book")
            return []

    def get_order_details(self, order_id: str) -> OrderDetail | None:
        """Get details of a specific order."""
        auth = get_upstox_auth()
        api = upstox_client.OrderApi(auth.get_api_client())
        try:
            resp = api.get_order_details(api_version="2.0", order_id=order_id)
            o = resp.data if resp.data else None
            if o is None:
                return None
            return OrderDetail(
                order_id=getattr(o, "order_id", ""),
                status=getattr(o, "status", ""),
                instrument_token=getattr(o, "instrument_token", ""),
                quantity=getattr(o, "quantity", 0),
                filled_quantity=getattr(o, "filled_quantity", 0),
                price=getattr(o, "price", 0.0),
                average_price=getattr(o, "average_price", 0.0),
                transaction_type=getattr(o, "transaction_type", ""),
                product=getattr(o, "product", ""),
                order_type=getattr(o, "order_type", ""),
                trading_symbol=getattr(o, "trading_symbol", ""),
                exchange=getattr(o, "exchange", ""),
            )
        except Exception:
            logger.exception("Failed to fetch order details for %s", order_id)
            return None


_order_client: OrderClient | None = None


def get_order_client() -> OrderClient:
    global _order_client
    if _order_client is None:
        _order_client = OrderClient()
    return _order_client
