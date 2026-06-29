"""Redis-backed event bus for inter-agent communication."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Callable, Coroutine

import redis.asyncio as aioredis

from backend.core.config import get_config

logger = logging.getLogger(__name__)

# Channel names
CH_SIGNALS = "signals"          # Market Analyst → Risk Manager
CH_ORDERS = "orders"            # Risk Manager → Trade Executor
CH_POSITIONS = "positions"      # Trade Executor → Dashboard
CH_AGENT_STATUS = "agent_status"  # All agents → Dashboard
CH_DASHBOARD = "dashboard"      # Aggregated feed for frontend


Callback = Callable[[str, dict[str, Any]], Coroutine[Any, Any, None]]


class EventBus:
    """Pub/sub event bus backed by Redis for real-time inter-agent messaging."""

    def __init__(self) -> None:
        self._redis: aioredis.Redis | None = None
        self._pubsub: aioredis.client.PubSub | None = None
        self._subscribers: dict[str, list[Callback]] = {}
        self._listener_task: asyncio.Task | None = None

    async def connect(self) -> None:
        cfg = get_config()
        self._redis = aioredis.from_url(cfg.redis.url, decode_responses=True)
        self._pubsub = self._redis.pubsub()
        logger.info("EventBus connected to Redis")

    async def disconnect(self) -> None:
        if self._listener_task and not self._listener_task.done():
            self._listener_task.cancel()
        if self._pubsub:
            await self._pubsub.unsubscribe()
            await self._pubsub.close()
        if self._redis:
            await self._redis.close()
        logger.info("EventBus disconnected")

    async def publish(self, channel: str, data: dict[str, Any]) -> None:
        if self._redis is None:
            return  # Silently skip when Redis is not connected
        try:
            payload = json.dumps(data, default=str)
            await self._redis.publish(channel, payload)
        except Exception:
            logger.debug("EventBus publish failed on channel %s", channel)

    def subscribe(self, channel: str, callback: Callback) -> None:
        self._subscribers.setdefault(channel, []).append(callback)

    async def start_listening(self) -> None:
        if self._pubsub is None:
            raise RuntimeError("EventBus not connected")

        channels = list(self._subscribers.keys())
        if not channels:
            return

        await self._pubsub.subscribe(*channels)
        self._listener_task = asyncio.create_task(self._listen_loop())
        logger.info("EventBus listening on channels: %s", channels)

    async def _listen_loop(self) -> None:
        try:
            async for message in self._pubsub.listen():
                if message["type"] != "message":
                    continue
                channel = message["channel"]
                try:
                    data = json.loads(message["data"])
                except (json.JSONDecodeError, TypeError):
                    continue

                callbacks = self._subscribers.get(channel, [])
                for cb in callbacks:
                    try:
                        await cb(channel, data)
                    except Exception:
                        logger.exception("Error in EventBus callback for %s", channel)
        except asyncio.CancelledError:
            pass

    # Convenience: store/retrieve state in Redis hashes
    async def set_state(self, key: str, field: str, value: Any) -> None:
        if self._redis:
            await self._redis.hset(key, field, json.dumps(value, default=str))

    async def get_state(self, key: str, field: str) -> Any | None:
        if self._redis:
            raw = await self._redis.hget(key, field)
            return json.loads(raw) if raw else None
        return None

    async def get_all_state(self, key: str) -> dict[str, Any]:
        if self._redis:
            raw = await self._redis.hgetall(key)
            return {k: json.loads(v) for k, v in raw.items()}
        return {}


# Singleton
_event_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    global _event_bus
    if _event_bus is None:
        _event_bus = EventBus()
    return _event_bus
