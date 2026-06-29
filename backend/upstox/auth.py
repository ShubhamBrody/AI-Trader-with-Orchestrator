"""Upstox OAuth2 authentication flow and token management."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import upstox_client

from backend.core.config import get_config

logger = logging.getLogger(__name__)

TOKEN_CACHE_FILE = Path(__file__).parent.parent / ".token_cache"

AUTH_DIALOG_URL = "https://api.upstox.com/v2/login/authorization/dialog"
TOKEN_URL = "https://api.upstox.com/v2/login/authorization/token"


@dataclass
class TokenData:
    access_token: str = ""
    extended_token: str = ""
    expires_at: float = 0.0
    is_valid: bool = False

    @property
    def expired(self) -> bool:
        return time.time() >= self.expires_at


class UpstoxAuth:
    """Manages Upstox OAuth2 authentication lifecycle."""

    def __init__(self) -> None:
        self._token: TokenData = TokenData()
        self._api_client: upstox_client.ApiClient | None = None
        self._try_load_cached_token()

    # ── Public API ─────────────────────────────────────────

    def get_login_url(self) -> str:
        """Build the OAuth2 authorization URL the user must open in a browser."""
        cfg = get_config()
        params = {
            "response_type": "code",
            "client_id": cfg.upstox.api_key,
            "redirect_uri": cfg.upstox.redirect_uri,
        }
        qs = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{AUTH_DIALOG_URL}?{qs}"

    async def exchange_code(self, auth_code: str) -> TokenData:
        """Exchange authorization code for access token."""
        cfg = get_config()
        payload = {
            "code": auth_code,
            "client_id": cfg.upstox.api_key,
            "client_secret": cfg.upstox.api_secret,
            "redirect_uri": cfg.upstox.redirect_uri,
            "grant_type": "authorization_code",
        }
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }

        async with httpx.AsyncClient() as client:
            resp = await client.post(TOKEN_URL, data=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        self._token = TokenData(
            access_token=data.get("access_token", ""),
            extended_token=data.get("extended_token", ""),
            # Upstox tokens are valid until ~3:30 AM next day
            expires_at=time.time() + 20 * 3600,
            is_valid=True,
        )
        self._persist_token()
        self._rebuild_api_client()
        logger.info("Upstox token acquired successfully")
        return self._token

    def set_token(self, access_token: str) -> None:
        """Manually set an access token (e.g., from manual generation on Upstox portal)."""
        self._token = TokenData(
            access_token=access_token,
            expires_at=time.time() + 20 * 3600,
            is_valid=True,
        )
        self._persist_token()
        self._rebuild_api_client()

    @property
    def token(self) -> TokenData:
        return self._token

    @property
    def is_authenticated(self) -> bool:
        return self._token.is_valid and not self._token.expired

    def get_api_client(self) -> upstox_client.ApiClient:
        """Return configured upstox ApiClient. Raises if not authenticated."""
        if not self.is_authenticated:
            raise RuntimeError("Not authenticated with Upstox. Call exchange_code() or set_token() first.")
        if self._api_client is None:
            self._rebuild_api_client()
        return self._api_client  # type: ignore[return-value]

    def rebuild_client(self) -> None:
        """Force-rebuild the API client (e.g. after sandbox/live mode switch)."""
        if self._token.is_valid:
            self._rebuild_api_client()

    def get_configuration(self) -> upstox_client.Configuration:
        """Return an upstox Configuration object with the current token."""
        cfg = get_config()
        configuration = upstox_client.Configuration()
        configuration.access_token = self._token.access_token
        if cfg.is_sandbox:
            configuration.sandbox = True
        return configuration

    # ── Private ────────────────────────────────────────────

    def _rebuild_api_client(self) -> None:
        configuration = self.get_configuration()
        self._api_client = upstox_client.ApiClient(configuration)

    def _persist_token(self) -> None:
        try:
            TOKEN_CACHE_FILE.write_text(
                f"{self._token.access_token}\n{self._token.expires_at}\n{self._token.extended_token}"
            )
        except OSError:
            logger.warning("Could not persist token to disk")

    def _try_load_cached_token(self) -> None:
        if not TOKEN_CACHE_FILE.exists():
            return
        try:
            parts = TOKEN_CACHE_FILE.read_text().strip().split("\n")
            if len(parts) >= 2:
                access_token = parts[0]
                expires_at = float(parts[1])
                extended_token = parts[2] if len(parts) > 2 else ""
                if time.time() < expires_at:
                    self._token = TokenData(
                        access_token=access_token,
                        extended_token=extended_token,
                        expires_at=expires_at,
                        is_valid=True,
                    )
                    self._rebuild_api_client()
                    logger.info("Loaded cached Upstox token (expires in %.0f min)",
                                (expires_at - time.time()) / 60)
        except (ValueError, OSError):
            pass


# Singleton
_auth: UpstoxAuth | None = None


def get_upstox_auth() -> UpstoxAuth:
    global _auth
    if _auth is None:
        _auth = UpstoxAuth()
    return _auth
