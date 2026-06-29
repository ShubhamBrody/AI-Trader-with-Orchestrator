"""Auth routes - Upstox OAuth2 flow with automatic browser redirect."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Query
from fastapi.responses import RedirectResponse, HTMLResponse
from pydantic import BaseModel

from backend.upstox.auth import get_upstox_auth

router = APIRouter()
logger = logging.getLogger(__name__)

DASHBOARD_URL = "http://localhost:3000"


class TokenResponse(BaseModel):
    status: str
    message: str


class ManualTokenRequest(BaseModel):
    access_token: str


@router.get("/login")
async def login():
    """Redirect browser to Upstox OAuth2 login page."""
    auth = get_upstox_auth()
    url = auth.get_login_url()
    return RedirectResponse(url=url)


@router.get("/callback")
async def auth_callback_redirect(code: str = Query(None), error: str = Query(None)):
    """Handle GET redirect from Upstox after user logs in.

    Upstox redirects here with ?code=... after successful login.
    We exchange the code for a token, then redirect to the dashboard.
    """
    if error:
        logger.error("Upstox auth error: %s", error)
        return HTMLResponse(
            content=_result_page(False, f"Upstox returned an error: {error}"),
            status_code=400,
        )

    if not code:
        return HTMLResponse(
            content=_result_page(False, "No authorization code received from Upstox."),
            status_code=400,
        )

    auth = get_upstox_auth()
    try:
        token = await auth.exchange_code(code)
        if token and token.is_valid:
            logger.info("Upstox authentication successful")
            return HTMLResponse(content=_result_page(True, "Authenticated successfully!"))
        else:
            return HTMLResponse(
                content=_result_page(False, "Token exchange returned invalid token."),
                status_code=500,
            )
    except Exception as e:
        logger.exception("Token exchange failed")
        return HTMLResponse(
            content=_result_page(False, f"Token exchange failed: {e}"),
            status_code=500,
        )


@router.post("/set-token", response_model=TokenResponse)
async def set_manual_token(req: ManualTokenRequest):
    """Manually set an access token (for dev/testing)."""
    auth = get_upstox_auth()
    auth.set_token(req.access_token)
    return TokenResponse(status="ok", message="Token set")


@router.get("/status")
async def auth_status():
    """Check if authenticated."""
    auth = get_upstox_auth()
    return {"authenticated": auth.is_authenticated}


@router.get("/login-url")
async def get_login_url():
    """Return the Upstox login URL as JSON (for programmatic use)."""
    auth = get_upstox_auth()
    return {"url": auth.get_login_url()}


def _result_page(success: bool, message: str) -> str:
    """Generate a small HTML page that shows result and auto-redirects to dashboard."""
    color = "#22c55e" if success else "#ef4444"
    icon = "&#10004;" if success else "&#10008;"
    redirect_js = f'setTimeout(function(){{ window.location.href = "{DASHBOARD_URL}"; }}, 2000);' if success else ""

    return f"""<!DOCTYPE html>
<html>
<head>
    <title>Upstox Auth - {"Success" if success else "Error"}</title>
    <style>
        body {{
            background: #0f0f1a; color: #e2e2e8; font-family: system-ui, sans-serif;
            display: flex; align-items: center; justify-content: center;
            min-height: 100vh; margin: 0;
        }}
        .card {{
            background: #1e1e2e; border: 1px solid #313145; border-radius: 12px;
            padding: 48px; text-align: center; max-width: 420px;
        }}
        .icon {{ font-size: 48px; color: {color}; }}
        .msg {{ margin-top: 16px; font-size: 18px; }}
        .sub {{ margin-top: 12px; color: #8888a0; font-size: 14px; }}
        a {{ color: #6366f1; text-decoration: none; }}
        a:hover {{ text-decoration: underline; }}
    </style>
</head>
<body>
    <div class="card">
        <div class="icon">{icon}</div>
        <div class="msg">{message}</div>
        <div class="sub">
            {"Redirecting to dashboard..." if success else f'<a href="{DASHBOARD_URL}">Back to Dashboard</a>'}
        </div>
    </div>
    <script>{redirect_js}</script>
</body>
</html>"""
