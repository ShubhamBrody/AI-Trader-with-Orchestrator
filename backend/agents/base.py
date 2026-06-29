"""Base agent interface for all trading agents."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any


class AgentStatus(str, Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    ERROR = "ERROR"
    STOPPED = "STOPPED"


class BaseAgent(ABC):
    """Abstract base class for all trading agents."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.status = AgentStatus.IDLE
        self.last_action: str = ""
        self.last_action_time: str = ""
        self.error_message: str = ""
        self.logger = logging.getLogger(f"agent.{name}")

    @abstractmethod
    async def start(self) -> None:
        """Initialize and start the agent."""
        ...

    @abstractmethod
    async def stop(self) -> None:
        """Gracefully stop the agent."""
        ...

    @abstractmethod
    async def run_cycle(self) -> Any:
        """Execute one cycle of the agent's main logic."""
        ...

    def get_status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status.value,
            "last_action": self.last_action,
            "last_action_time": self.last_action_time,
            "error": self.error_message,
        }

    def _set_running(self, action: str = "") -> None:
        from datetime import datetime
        self.status = AgentStatus.RUNNING
        self.last_action = action
        self.last_action_time = datetime.now().isoformat()
        self.error_message = ""

    def _set_idle(self) -> None:
        self.status = AgentStatus.IDLE

    def _set_error(self, msg: str) -> None:
        self.status = AgentStatus.ERROR
        self.error_message = msg
        self.logger.error("Agent %s error: %s", self.name, msg)
