"""Inbound HTTP authentication and transport security helpers for streamable-http."""

import hmac
from collections.abc import Sequence

from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_EXEMPT_PATHS = frozenset({"/health"})


def is_loopback_host(host: str) -> bool:
    """Return True if ``host`` refers to a local loopback interface."""
    return host.strip().lower() in LOOPBACK_HOSTS


def build_transport_security(settings) -> TransportSecuritySettings | None:
    """Build :class:`TransportSecuritySettings` from settings, or ``None`` for SDK defaults."""
    allowed_hosts = settings.get_allowed_hosts()
    allowed_origins = settings.get_allowed_origins()
    if not allowed_hosts and not allowed_origins:
        return None
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
        validate_host=bool(allowed_hosts),
        validate_origin=bool(allowed_origins),
    )


def _extract_bearer_token(headers: Sequence[tuple[bytes, bytes]]) -> str | None:
    """Extract the bearer token from ASGI request headers (case-insensitive scheme)."""
    auth_value: str | None = None
    for key, value in headers:
        if key.lower() == b"authorization":
            auth_value = value.decode("latin-1")
            break
    if not auth_value:
        return None
    if len(auth_value) < 7 or auth_value[:7].lower() != "bearer ":
        return None
    token = auth_value[7:].strip()
    return token or None


class BearerAuthMiddleware:
    """Pure ASGI middleware enforcing static Bearer token authentication.

    Implemented directly against the ASGI interface (instead of ``BaseHTTPMiddleware``)
    so Streamable HTTP / SSE responses are never buffered.
    """

    def __init__(
        self,
        app: ASGIApp,
        tokens: Sequence[str],
        *,
        exempt_paths: frozenset[str] = DEFAULT_EXEMPT_PATHS,
    ) -> None:
        cleaned = tuple(t.strip() for t in tokens if t and t.strip())
        if not cleaned:
            raise ValueError("BearerAuthMiddleware requires at least one non-empty token.")
        self._app = app
        self._tokens = tuple(t.encode("utf-8") for t in cleaned)
        self._exempt_paths = exempt_paths

    def _is_authorized(self, candidate: str | None) -> bool:
        if candidate is None:
            return False
        candidate_bytes = candidate.encode("utf-8")
        matched = False
        for expected in self._tokens:
            if hmac.compare_digest(candidate_bytes, expected):
                matched = True
        return matched

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        if scope.get("method") == "GET" and scope.get("path") in self._exempt_paths:
            await self._app(scope, receive, send)
            return

        token = _extract_bearer_token(scope.get("headers", ()))
        if self._is_authorized(token):
            await self._app(scope, receive, send)
            return

        response = JSONResponse(
            {"error": "unauthorized", "message": "Invalid or missing Bearer token."},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
        await response(scope, receive, send)
