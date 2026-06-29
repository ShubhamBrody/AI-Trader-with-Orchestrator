"""Agent routes — status, manual triggers, and emergency controls."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from backend.core.orchestrator import get_orchestrator

router = APIRouter()


@router.get("/status")
async def agent_status():
    """Get status of all agents."""
    orch = get_orchestrator()
    return orch.get_full_status()


@router.post("/scan")
async def trigger_scan():
    """Manually trigger stock scanning."""
    orch = get_orchestrator()
    picks = await orch.trigger_scan()
    return {"status": "ok", "picks": picks or []}


@router.get("/scan/stream")
async def trigger_scan_stream():
    """Stream scan progress via Server-Sent Events, then return picks."""
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def on_progress(msg: str) -> None:
        await queue.put(msg)

    async def run_and_signal() -> list[dict]:
        orch = get_orchestrator()
        picks = await orch.trigger_scan(on_progress=on_progress)
        await queue.put(None)  # sentinel — stream is done
        return picks

    task = asyncio.create_task(run_and_signal())

    async def event_stream():
        while True:
            msg = await queue.get()
            if msg is None:
                break
            yield f"data: {json.dumps({'type': 'progress', 'message': msg})}\n\n"
        picks = await task
        yield f"data: {json.dumps({'type': 'done', 'picks': picks or []}, default=str)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/emergency-stop")
async def emergency_stop():
    """Emergency: stop all trading and close positions."""
    orch = get_orchestrator()
    await orch.emergency_stop()
    return {"status": "ok", "message": "Emergency stop executed"}


@router.post("/resume")
async def resume_trading():
    """Resume trading after emergency stop or risk halt."""
    orch = get_orchestrator()
    await orch.resume_trading()
    return {"status": "ok", "message": "Trading resumed"}
