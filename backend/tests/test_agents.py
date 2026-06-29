"""Unit tests for agents — BaseAgent, ScoutAgent, and event bus."""

from __future__ import annotations

import asyncio
from unittest.mock import patch, MagicMock, AsyncMock

import pytest

from backend.agents.base import BaseAgent, AgentStatus


# ── BaseAgent tests ───────────────────────────────────────


class ConcreteAgent(BaseAgent):
    """Minimal concrete agent for testing the ABC."""

    def __init__(self):
        super().__init__("test_agent")
        self.cycles_run = 0

    async def start(self):
        self._set_running("started")

    async def stop(self):
        self._set_idle()

    async def run_cycle(self):
        self._set_running("cycle")
        self.cycles_run += 1
        self._set_idle()
        return {"cycles": self.cycles_run}


class TestBaseAgent:
    def test_initial_state(self):
        agent = ConcreteAgent()
        assert agent.name == "test_agent"
        assert agent.status == AgentStatus.IDLE
        assert agent.last_action == ""
        assert agent.error_message == ""

    @pytest.mark.asyncio
    async def test_start_sets_running(self):
        agent = ConcreteAgent()
        await agent.start()
        assert agent.status == AgentStatus.RUNNING
        assert agent.last_action == "started"

    @pytest.mark.asyncio
    async def test_stop_sets_idle(self):
        agent = ConcreteAgent()
        await agent.start()
        await agent.stop()
        assert agent.status == AgentStatus.IDLE

    @pytest.mark.asyncio
    async def test_run_cycle(self):
        agent = ConcreteAgent()
        result = await agent.run_cycle()
        assert result == {"cycles": 1}
        assert agent.cycles_run == 1

    def test_set_error(self):
        agent = ConcreteAgent()
        agent._set_error("something broke")
        assert agent.status == AgentStatus.ERROR
        assert agent.error_message == "something broke"

    def test_get_status(self):
        agent = ConcreteAgent()
        status = agent.get_status()
        assert status["name"] == "test_agent"
        assert status["status"] == "IDLE"
        assert "error" in status

    def test_set_running_records_time(self):
        agent = ConcreteAgent()
        agent._set_running("test action")
        assert agent.last_action == "test action"
        assert agent.last_action_time != ""


# ── EventBus unit tests ──────────────────────────────────


class TestEventBus:
    def test_subscribe_registers_callback(self):
        from backend.core.events import EventBus

        bus = EventBus()
        callback = AsyncMock()
        bus.subscribe("test_channel", callback)
        assert "test_channel" in bus._subscribers
        assert callback in bus._subscribers["test_channel"]

    @pytest.mark.asyncio
    async def test_publish_without_redis_is_silent(self):
        from backend.core.events import EventBus

        bus = EventBus()  # _redis is None
        # Should not raise
        await bus.publish("test_channel", {"key": "value"})

    @pytest.mark.asyncio
    async def test_set_state_without_redis_is_safe(self):
        from backend.core.events import EventBus

        bus = EventBus()
        # Should not raise
        await bus.set_state("key", "field", "value")

    @pytest.mark.asyncio
    async def test_get_state_without_redis_returns_none(self):
        from backend.core.events import EventBus

        bus = EventBus()
        result = await bus.get_state("key", "field")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_all_state_without_redis_returns_empty(self):
        from backend.core.events import EventBus

        bus = EventBus()
        result = await bus.get_all_state("key")
        assert result == {}


# ── ScoutAgent unit tests ─────────────────────────────────


class TestScoutAgent:
    @pytest.mark.asyncio
    async def test_scout_start(self, patch_config):
        from backend.agents.scout import ScoutAgent

        agent = ScoutAgent()
        await agent.start()
        assert agent.status == AgentStatus.RUNNING

    @pytest.mark.asyncio
    async def test_scout_stop(self, patch_config):
        from backend.agents.scout import ScoutAgent

        agent = ScoutAgent()
        await agent.start()
        await agent.stop()
        assert agent.status == AgentStatus.IDLE

    @pytest.mark.asyncio
    async def test_scout_run_cycle_no_screener_results(self, patch_config, patch_db):
        from backend.agents.scout import ScoutAgent

        agent = ScoutAgent()
        with patch.object(agent._screener, "screen_universe", return_value=[]):
            result = await agent.run_cycle()

        assert result == []
        assert agent.status == AgentStatus.IDLE
