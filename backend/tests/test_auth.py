"""Unit tests for backend.upstox.auth — UpstoxAuth + TokenData."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import patch, MagicMock, AsyncMock

import pytest

from backend.upstox.auth import UpstoxAuth, TokenData, TOKEN_CACHE_FILE


# ── TokenData unit tests ──────────────────────────────────


class TestTokenData:
    def test_default_token_is_invalid(self):
        t = TokenData()
        assert t.access_token == ""
        assert t.is_valid is False
        assert t.expired is True  # expires_at=0 → always expired

    def test_valid_token_not_expired(self):
        t = TokenData(
            access_token="abc123",
            expires_at=time.time() + 3600,
            is_valid=True,
        )
        assert t.expired is False
        assert t.is_valid is True

    def test_expired_token(self):
        t = TokenData(
            access_token="abc123",
            expires_at=time.time() - 10,
            is_valid=True,
        )
        assert t.expired is True


# ── UpstoxAuth unit tests ─────────────────────────────────


class TestUpstoxAuth:
    @patch.object(UpstoxAuth, "_try_load_cached_token")
    def test_init_tries_cache(self, mock_load):
        auth = UpstoxAuth()
        mock_load.assert_called_once()

    @patch.object(UpstoxAuth, "_try_load_cached_token")
    def test_is_authenticated_false_by_default(self, mock_load):
        auth = UpstoxAuth()
        assert auth.is_authenticated is False

    @patch.object(UpstoxAuth, "_try_load_cached_token")
    def test_set_token_makes_authenticated(self, mock_load):
        auth = UpstoxAuth()
        auth.set_token("my-access-token")
        assert auth.is_authenticated is True
        assert auth.token.access_token == "my-access-token"

    @patch.object(UpstoxAuth, "_try_load_cached_token")
    def test_get_login_url(self, mock_load, patch_config):
        auth = UpstoxAuth()
        url = auth.get_login_url()
        assert "api.upstox.com" in url
        assert "response_type=code" in url
        assert "client_id=test-api-key" in url
        assert "redirect_uri=" in url

    @patch.object(UpstoxAuth, "_try_load_cached_token")
    def test_get_api_client_raises_when_unauthenticated(self, mock_load):
        auth = UpstoxAuth()
        with pytest.raises(RuntimeError, match="Not authenticated"):
            auth.get_api_client()

    @patch.object(UpstoxAuth, "_try_load_cached_token")
    def test_persist_and_load_token(self, mock_load, tmp_path, monkeypatch):
        """Token round-trips through file cache."""
        cache_file = tmp_path / ".token_cache"
        import backend.upstox.auth as auth_mod
        monkeypatch.setattr(auth_mod, "TOKEN_CACHE_FILE", cache_file)

        auth = UpstoxAuth()
        auth.set_token("persisted-token")

        assert cache_file.exists()
        content = cache_file.read_text()
        assert "persisted-token" in content

    @pytest.mark.asyncio
    @patch.object(UpstoxAuth, "_try_load_cached_token")
    async def test_exchange_code_success(self, mock_load, patch_config):
        auth = UpstoxAuth()

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "access_token": "exchanged-token",
            "extended_token": "ext-token",
        }
        mock_response.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            token = await auth.exchange_code("auth-code-123")

        assert token.access_token == "exchanged-token"
        assert token.is_valid is True
        assert auth.is_authenticated is True

    @pytest.mark.asyncio
    @patch.object(UpstoxAuth, "_try_load_cached_token")
    async def test_exchange_code_http_error(self, mock_load, patch_config):
        auth = UpstoxAuth()

        import httpx
        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "401", request=MagicMock(), response=MagicMock(status_code=401)
        )

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            with pytest.raises(httpx.HTTPStatusError):
                await auth.exchange_code("bad-code")

        assert auth.is_authenticated is False


class TestTokenCacheLoading:
    def test_load_valid_cache(self, tmp_path, monkeypatch, patch_config):
        """Auth loads a non-expired token from the cache file."""
        cache_file = tmp_path / ".token_cache"
        expires = time.time() + 7200
        cache_file.write_text(f"cached-access-token\n{expires}\ncached-ext-token")

        import backend.upstox.auth as auth_mod
        monkeypatch.setattr(auth_mod, "TOKEN_CACHE_FILE", cache_file)

        auth = UpstoxAuth()
        assert auth.is_authenticated is True
        assert auth.token.access_token == "cached-access-token"

    def test_load_expired_cache(self, tmp_path, monkeypatch, patch_config):
        """Auth ignores an expired token cache."""
        cache_file = tmp_path / ".token_cache"
        expires = time.time() - 100
        cache_file.write_text(f"old-token\n{expires}\n")

        import backend.upstox.auth as auth_mod
        monkeypatch.setattr(auth_mod, "TOKEN_CACHE_FILE", cache_file)

        auth = UpstoxAuth()
        assert auth.is_authenticated is False

    def test_no_cache_file(self, tmp_path, monkeypatch, patch_config):
        cache_file = tmp_path / ".token_cache_missing"
        import backend.upstox.auth as auth_mod
        monkeypatch.setattr(auth_mod, "TOKEN_CACHE_FILE", cache_file)

        auth = UpstoxAuth()
        assert auth.is_authenticated is False
