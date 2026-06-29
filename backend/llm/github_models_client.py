"""GitHub Models client via Azure AI Inference SDK for research-heavy tasks."""

from __future__ import annotations

import logging
from typing import Any

from azure.ai.inference import ChatCompletionsClient
from azure.ai.inference.models import SystemMessage, UserMessage
from azure.core.credentials import AzureKeyCredential

from backend.core.config import get_config

logger = logging.getLogger(__name__)

GITHUB_MODELS_ENDPOINT = "https://models.inference.ai.azure.com"


class GitHubModelsClient:
    """Client for GitHub Models API (Azure AI Inference).

    Used by the Scout agent for daily research tasks where depth
    of analysis matters more than latency.
    """

    def __init__(self) -> None:
        cfg = get_config()
        self._model = cfg.llm.github_model
        self._client = ChatCompletionsClient(
            endpoint=GITHUB_MODELS_ENDPOINT,
            credential=AzureKeyCredential(cfg.llm.github_token),
        )

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        max_tokens: int = 4000,
    ) -> str:
        """Send a chat completion request to GitHub Models."""
        try:
            response = self._client.complete(
                messages=[
                    SystemMessage(content=system_prompt),
                    UserMessage(content=user_prompt),
                ],
                model=self._model,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return response.choices[0].message.content.strip()
        except Exception:
            logger.exception("GitHub Models chat failed")
            return ""

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        """Request JSON response from GitHub Models."""
        import json
        system_prompt += "\n\nRespond ONLY with valid JSON. No markdown, no explanation."
        text = self.chat(system_prompt, user_prompt, temperature)
        # Strip markdown code fences if present
        text = text.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
        text = text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            logger.error("Failed to parse JSON from GitHub Models response: %s", text[:200])
            return {}

    def is_available(self) -> bool:
        """Check if the GitHub Models API is accessible."""
        cfg = get_config()
        return bool(cfg.llm.github_token)


_github: GitHubModelsClient | None = None


def get_github_models_client() -> GitHubModelsClient:
    global _github
    if _github is None:
        _github = GitHubModelsClient()
    return _github
