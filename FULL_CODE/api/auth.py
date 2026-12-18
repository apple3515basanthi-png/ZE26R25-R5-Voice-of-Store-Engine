"""Reusable request authorization dependencies for current and future API routers."""
from __future__ import annotations

from fastapi import HTTPException, Request

from .services.authentication import InvalidCSRF, InvalidSession


def get_current_principal(request: Request) -> dict:
    """Require a valid local cookie session; use as a FastAPI Depends target."""
    if not request.app.state.local_client_check(request):
        raise HTTPException(status_code=403, detail="API is restricted to local development")
    service = request.app.state.auth_service
    if service is None:
        raise HTTPException(status_code=503, detail="Authentication storage is unavailable")
    try:
        return service.authenticate(request.cookies.get("zenith_session"))
    except InvalidSession as exc:
        raise HTTPException(status_code=401, detail="Authentication required") from exc


def require_allowed_origin(request: Request) -> None:
    """Reject missing or unapproved browser origins for state-changing routes."""
    origin = request.headers.get("origin", "").rstrip("/")
    if not origin or origin not in request.app.state.settings.allowed_origins:
        raise HTTPException(status_code=403, detail="Request origin is not allowed")


def require_csrf(request: Request, principal: dict) -> None:
    """Check origin and session-bound CSRF token for every state-changing API."""
    require_allowed_origin(request)
    try:
        request.app.state.auth_service.validate_csrf(principal, request.headers.get("X-CSRF-Token"))
    except InvalidCSRF as exc:
        raise HTTPException(status_code=403, detail="A valid CSRF token is required") from exc


def can_access_region(principal: dict, region: str | None) -> bool:
    """Administrators have global access; regional managers need an exact region."""
    return principal["role"] == "administrator" or (
        region is not None and region == principal["assigned_region"]
    )


def require_region_access(principal: dict, region: str | None) -> None:
    if not can_access_region(principal, region):
        raise HTTPException(status_code=403, detail="Feedback is outside the user's assigned region or unresolved")
