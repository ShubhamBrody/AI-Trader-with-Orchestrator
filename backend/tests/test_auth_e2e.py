"""End-to-end tests for the Upstox OAuth2 authentication flow.

These test the full HTTP round-trip through the FastAPI app including
redirects, callbacks, status checks, and manual token setting.
"""

from __future__ import annotations

import time
from unittest.mock import patch, MagicMock, AsyncMock

import pytest

from backend.upstox.auth import TokenData


class TestLoginRedirect:
    """GET /api/auth/login should redirect the browser to Upstox."""

    def test_login_redirects_to_upstox(self, client, patch_auth, mock_auth):
        resp = client.get("/api/auth/login", follow_redirects=False)
        assert resp.status_code in (302, 307)
        location = resp.headers["location"]
        assert "api.upstox.com" in location
        assert "response_type=code" in location

    def test_login_url_json_endpoint(self, client, patch_auth, mock_auth):
        resp = client.get("/api/auth/login-url")
        assert resp.status_code == 200
        data = resp.json()
        assert "url" in data
        assert "api.upstox.com" in data["url"]


class TestAuthCallback:
    """GET /api/auth/callback handles the redirect from Upstox."""

    def test_callback_success(self, client, patch_auth, mock_auth):
        """Successful code exchange returns HTML success page."""
        mock_auth.exchange_code = AsyncMock(return_value=TokenData(
            access_token="new-token",
            expires_at=time.time() + 72000,
            is_valid=True,
        ))

        resp = client.get("/api/auth/callback?code=AUTH_CODE_123")
        assert resp.status_code == 200
        assert "Authenticated successfully" in resp.text
        assert "Redirecting to dashboard" in resp.text

    def test_callback_with_error_param(self, client, patch_auth):
        """Upstox sends error= query param on failure."""
        resp = client.get("/api/auth/callback?error=access_denied")
        assert resp.status_code == 400
        assert "error" in resp.text.lower() or "access_denied" in resp.text

    def test_callback_no_code(self, client, patch_auth):
        """Missing code parameter returns error page."""
        resp = client.get("/api/auth/callback")
        assert resp.status_code == 400
        assert "No authorization code" in resp.text

    def test_callback_exchange_fails(self, client, patch_auth, mock_auth):
        """Token exchange HTTP error returns 500 error page."""
        mock_auth.exchange_code = AsyncMock(side_effect=Exception("network error"))

        resp = client.get("/api/auth/callback?code=SOME_CODE")
        assert resp.status_code == 500
        assert "Token exchange failed" in resp.text

    def test_callback_invalid_token(self, client, patch_auth, mock_auth):
        """Token exchange returns invalid token → error page."""
        mock_auth.exchange_code = AsyncMock(return_value=TokenData(
            access_token="",
            is_valid=False,
        ))

        resp = client.get("/api/auth/callback?code=SOME_CODE")
        assert resp.status_code == 500
        assert "invalid token" in resp.text.lower()


class TestAuthStatus:
    """GET /api/auth/status returns JSON auth state."""

    def test_status_authenticated(self, client, patch_auth):
        resp = client.get("/api/auth/status")
        assert resp.status_code == 200
        assert resp.json()["authenticated"] is True

    def test_status_unauthenticated(self, client, patch_auth_unauthenticated):
        resp = client.get("/api/auth/status")
        assert resp.status_code == 200
        assert resp.json()["authenticated"] is False


class TestManualToken:
    """POST /api/auth/set-token for dev/testing manual token injection."""

    def test_set_token(self, client, patch_auth, mock_auth):
        resp = client.post(
            "/api/auth/set-token",
            json={"access_token": "manual-token-xyz"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        mock_auth.set_token.assert_called_once_with("manual-token-xyz")

    def test_set_token_missing_body(self, client, patch_auth):
        """Missing request body returns 422 validation error."""
        resp = client.post("/api/auth/set-token", json={})
        assert resp.status_code == 422
