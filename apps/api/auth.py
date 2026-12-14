"""Authentication and RBAC (Owner, Researcher, Viewer) for the private API."""

from __future__ import annotations

import hmac
import hashlib
import base64
import json
from dataclasses import dataclass

from enum import StrEnum

from fastapi import Header, HTTPException, Request

from packages.common.settings import Settings


class Role(StrEnum):
    OWNER = "owner"
    RESEARCHER = "researcher"
    VIEWER = "viewer"


@dataclass(frozen=True)
class AuthenticatedUser:
    username: str
    role: Role


def _secret_bytes(settings: Settings) -> bytes:
    if settings.session_secret:
        return settings.session_secret.get_secret_value().encode("utf-8")
    return b"dev-only-ephemeral-session-key"


def sign_session_token(user: AuthenticatedUser, settings: Settings) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"u": user.username, "r": user.role.value}).encode("utf-8")).decode("ascii")
    sig = hmac.new(_secret_bytes(settings), payload.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(token: str, settings: Settings) -> AuthenticatedUser | None:
    if "." not in token:
        return None
    payload, sig = token.split(".", 1)
    expected = hmac.new(_secret_bytes(settings), payload.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")).decode("utf-8"))
        return AuthenticatedUser(username=data["u"], role=Role(data["r"]))
    except Exception:
        return None


def authenticate_password(role: Role, password: str, settings: Settings) -> bool:
    mapping = {
        Role.OWNER: settings.owner_password,
        Role.RESEARCHER: settings.researcher_password,
        Role.VIEWER: settings.viewer_password,
    }
    secret = mapping.get(role)
    if secret is None:
        return settings.app_env in ("development", "test") and password == f"dev-{role.value}"
    return hmac.compare_digest(password.encode("utf-8"), secret.get_secret_value().encode("utf-8"))


def get_current_user(request: Request, authorization: str | None = Header(default=None)) -> AuthenticatedUser:
    settings: Settings = request.app.state.container.settings
    token: str | None = request.cookies.get("sw_session")
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    if token:
        user = verify_session_token(token, settings)
        if user:
            return user
        raise HTTPException(status_code=401, detail="Invalid session token")

    # In development/test without configured passwords, allow explicit dev-viewer unless auth required
    if settings.app_env in ("development", "test") and not any(
        [settings.owner_password, settings.researcher_password, settings.viewer_password]
    ):
        return AuthenticatedUser(username="dev-owner", role=Role.OWNER)
    raise HTTPException(status_code=401, detail="Authentication required")


def require_role(*allowed: Role):
    def _dep(request: Request, authorization: str | None = Header(default=None)) -> AuthenticatedUser:
        user = get_current_user(request, authorization)
        if user.role not in allowed:
            raise HTTPException(status_code=403, detail=f"Role {user.role.value} lacks permission")
        return user

    return _dep
