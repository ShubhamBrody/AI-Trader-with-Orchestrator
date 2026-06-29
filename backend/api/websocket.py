"""WebSocket hub — real-time dashboard updates via Redis pub/sub relay."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.core.events import (
    get_event_bus,
    CH_DASHBOARD,
    CH_AGENT_STATUS,
    CH_SIGNALS,
    CH_ORDERS,
    CH_POSITIONS,
)

router = APIRouter()
logger = logging.getLogger(__name__)

# Connected WebSocket clients
_clients: set[WebSocket] = set()


async def broadcast(message: dict) -> None:
    """Send a JSON message to all connected WebSocket clients."""
    if not _clients:
        return
    payload = json.dumps(message, default=str)
    disconnected = set()
    for ws in _clients:
        try:
            await ws.send_text(payload)
        except Exception:
            disconnected.add(ws)
    _clients -= disconnected


async def _relay_events() -> None:
    """Subscribe to all Redis channels and relay to WebSocket clients."""
    event_bus = get_event_bus()

    async def on_dashboard(channel: str, data: dict):
        await broadcast({"channel": "dashboard", **data})

    async def on_agent_status(channel: str, data: dict):
        await broadcast({"channel": "agent_status", **data})

    async def on_signal(channel: str, data: dict):
        await broadcast({"channel": "signal", **data})

    async def on_order(channel: str, data: dict):
        await broadcast({"channel": "order", **data})

    async def on_position(channel: str, data: dict):
        await broadcast({"channel": "position", **data})

    try:
        event_bus.subscribe(CH_DASHBOARD, on_dashboard)
        event_bus.subscribe(CH_AGENT_STATUS, on_agent_status)
        event_bus.subscribe(CH_SIGNALS, on_signal)
        event_bus.subscribe(CH_ORDERS, on_order)
        event_bus.subscribe(CH_POSITIONS, on_position)
    except Exception:
        logger.warning("Could not subscribe to Redis channels for WebSocket relay")


# Start relay when first client connects
_relay_started = False


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    """WebSocket endpoint for real-time dashboard updates."""
    global _relay_started
    await ws.accept()
    _clients.add(ws)
    logger.info("WebSocket client connected (total: %d)", len(_clients))

    if not _relay_started:
        asyncio.create_task(_relay_events())
        _relay_started = True

    try:
        # Send initial status
        from backend.core.orchestrator import get_orchestrator
        status = get_orchestrator().get_full_status()
        await ws.send_text(json.dumps({"channel": "init", **status}, default=str))

        # Keep connection alive, process client messages
        while True:
            data = await ws.receive_text()
            try:
                msg = json.loads(data)
                await _handle_client_message(ws, msg)
            except json.JSONDecodeError:
                await ws.send_text(json.dumps({"error": "Invalid JSON"}))

    except WebSocketDisconnect:
        pass
    finally:
        _clients.discard(ws)
        logger.info("WebSocket client disconnected (total: %d)", len(_clients))


async def _handle_client_message(ws: WebSocket, msg: dict) -> None:
    """Handle commands from the dashboard client."""
    action = msg.get("action")
    from backend.core.orchestrator import get_orchestrator
    orch = get_orchestrator()

    if action == "ping":
        await ws.send_text(json.dumps({"channel": "pong", "ts": datetime.now().isoformat()}))

    elif action == "get_status":
        status = orch.get_full_status()
        await ws.send_text(json.dumps({"channel": "status", **status}, default=str))

    elif action == "emergency_stop":
        await orch.emergency_stop()
        await ws.send_text(json.dumps({"channel": "command", "result": "emergency_stop_executed"}))

    elif action == "resume":
        await orch.resume_trading()
        await ws.send_text(json.dumps({"channel": "command", "result": "trading_resumed"}))

    elif action == "trigger_scan":
        picks = await orch.trigger_scan()
        await ws.send_text(json.dumps({"channel": "scan_result", "picks": picks or []}, default=str))
