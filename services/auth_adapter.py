"""Authentication adapter to integrate BidAssist AI with existing Flask auth.

Supports:
- Flask session keys (e.g. `session["user_id"]`)
- Flask-Login (`current_user.is_authenticated`, `current_user.id`)
- Custom user resolver callback provided during blueprint initialization
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import wraps
from typing import Any, Callable, Optional

from flask import current_app, jsonify, redirect, request, session


@dataclass(frozen=True)
class AuthenticatedUser:
    """Normalized authenticated user context for BidAssist AI."""

    user_id: int
    user_name: str
    user_role: str = "bidder"


def _resolve_from_flask_login() -> Optional[AuthenticatedUser]:
    try:
        from flask_login import current_user  # type: ignore

        if getattr(current_user, "is_authenticated", False):
            raw_id = getattr(current_user, "id", None)
            if raw_id is not None:
                name = (
                    getattr(current_user, "full_name", None)
                    or getattr(current_user, "name", None)
                    or getattr(current_user, "username", None)
                    or getattr(current_user, "email", None)
                    or f"User #{raw_id}"
                )
                role = getattr(current_user, "role", "bidder") or "bidder"
                return AuthenticatedUser(user_id=int(raw_id), user_name=str(name), user_role=str(role))
    except Exception:
        return None
    return None


def get_current_user() -> Optional[AuthenticatedUser]:
    """Resolve the currently authenticated user from host app resolver, Flask-Login, or session."""
    ext = current_app.extensions.get("bidassist", {}) if current_app else {}
    custom_resolver: Optional[Callable[[], Any]] = ext.get("user_resolver")

    if custom_resolver is not None:
        resolved = custom_resolver()
        if resolved is None:
            return None
        if isinstance(resolved, AuthenticatedUser):
            return resolved
        if isinstance(resolved, dict) and resolved.get("user_id") is not None:
            return AuthenticatedUser(
                user_id=int(resolved["user_id"]),
                user_name=str(resolved.get("user_name") or f"User #{resolved['user_id']}"),
                user_role=str(resolved.get("user_role") or "bidder"),
            )
        if hasattr(resolved, "id"):
            return AuthenticatedUser(
                user_id=int(getattr(resolved, "id")),
                user_name=str(getattr(resolved, "name", None) or getattr(resolved, "username", "User")),
                user_role=str(getattr(resolved, "role", "bidder")),
            )

    config = ext.get("config")
    user_id_key = getattr(config, "session_user_id_key", "user_id")
    user_name_key = getattr(config, "session_user_name_key", "user_name")
    user_role_key = getattr(config, "session_user_role_key", "user_role")

    raw_session_uid = session.get(user_id_key)
    if raw_session_uid is not None:
        try:
            uid = int(raw_session_uid)
        except (TypeError, ValueError):
            return None
        return AuthenticatedUser(
            user_id=uid,
            user_name=str(session.get(user_name_key) or session.get("username") or f"User #{uid}"),
            user_role=str(session.get(user_role_key) or "bidder"),
        )

    return _resolve_from_flask_login()


def require_chatbot_auth(is_api: bool = True) -> Callable:
    """Protect chatbot page and API routes against unauthenticated access."""

    def decorator(view_fn: Callable) -> Callable:
        @wraps(view_fn)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            user = get_current_user()
            if user is None:
                ext = current_app.extensions.get("bidassist", {})
                config = ext.get("config")
                login_url = getattr(config, "login_url", "/login")
                if is_api or request.is_json or request.headers.get("Accept", "").startswith("application/json"):
                    return (
                        jsonify(
                            {
                                "error": "Authentication required to access BidAssist AI.",
                                "login_url": login_url,
                            }
                        ),
                        401,
                    )
                return redirect(login_url)
            return view_fn(user, *args, **kwargs)

        return wrapped

    return decorator
