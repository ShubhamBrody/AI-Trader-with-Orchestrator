"""Local Ollama LLM client for real-time trading decisions."""

from __future__ import annotations

import logging
from typing import Any

from ollama import Client

from backend.core.config import get_config

logger = logging.getLogger(__name__)


class OllamaClient:
    """Wrapper around the Ollama Python SDK for local LLM inference.

    Used by Market Analyst, Trade Executor, and Risk Manager agents
    for real-time decisions where latency matters.
    """

    def __init__(self) -> None:
        cfg = get_config()
        self._client = Client(host=cfg.llm.ollama_host)
        self._model = cfg.llm.ollama_model

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 2048,
    ) -> str:
        """Send a chat completion request and return the response text."""
        try:
            resp = self._client.chat(
                model=self._model,
                messages=messages,
                options={
                    "temperature": temperature,
                    "num_predict": max_tokens,
                },
            )
            content = resp.get("message", {}).get("content", "")
            return content.strip()
        except Exception:
            logger.exception("Ollama chat failed")
            return ""

    def chat_json(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        """Request JSON-formatted response from Ollama."""
        try:
            resp = self._client.chat(
                model=self._model,
                messages=messages,
                format="json",
                options={"temperature": temperature},
            )
            content = resp.get("message", {}).get("content", "")
            import json
            return json.loads(content)
        except Exception:
            logger.exception("Ollama JSON chat failed")
            return {}

    def generate(self, prompt: str, temperature: float = 0.3) -> str:
        """Simple text generation (non-chat mode)."""
        try:
            resp = self._client.generate(
                model=self._model,
                prompt=prompt,
                options={"temperature": temperature},
            )
            return resp.get("response", "").strip()
        except Exception:
            logger.exception("Ollama generate failed")
            return ""

    def is_available(self) -> bool:
        """Check if Ollama is running and the model is available."""
        try:
            models = self._client.list()
            available = [m.get("name", "") for m in models.get("models", [])]
            return any(self._model in m for m in available)
        except Exception:
            return False


_ollama: OllamaClient | None = None


def get_ollama_client() -> OllamaClient:
    global _ollama
    if _ollama is None:
        _ollama = OllamaClient()
    return _ollama
