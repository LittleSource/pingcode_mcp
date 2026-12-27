"""Unit tests for inbound Bearer auth middleware and HTTP transport security."""

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from pingcode_mcp.config import PingCodeSettings
from pingcode_mcp.errors import PingCodeConfigError
from pingcode_mcp.http_auth import BearerAuthMiddleware, build_transport_security
from pingcode_mcp.server import (
    create_server,
    create_streamable_http_app,
    validate_http_auth_policy,
)


def _dummy_app() -> Starlette:
    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    async def mcp_endpoint(_request: Request) -> JSONResponse:
        return JSONResponse({"ok": True})

    return Starlette(
        routes=[
            Route("/health", health, methods=["GET"]),
            Route("/mcp", mcp_endpoint, methods=["POST"]),
        ]
    )


async def test_bearer_middleware_exempt_and_auth_checks() -> None:
    app = BearerAuthMiddleware(_dummy_app(), ("token-a", "token-b"))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # /health is exempt
        res = await client.get("/health")
        assert res.status_code == 200
        assert res.json() == {"status": "ok"}

        # Missing header -> 401
        res = await client.post("/mcp")
        assert res.status_code == 401
        assert res.headers["www-authenticate"] == "Bearer"

        # Wrong scheme -> 401
        res = await client.post("/mcp", headers={"Authorization": "Basic abc"})
        assert res.status_code == 401

        # Wrong token -> 401
        res = await client.post("/mcp", headers={"Authorization": "Bearer wrong"})
        assert res.status_code == 401

        # Valid tokens (including case-insensitive scheme) -> 200
        res = await client.post("/mcp", headers={"Authorization": "bearer token-a"})
        assert res.status_code == 200
        assert res.json() == {"ok": True}

        res = await client.post("/mcp", headers={"Authorization": "Bearer token-b"})
        assert res.status_code == 200
        assert res.json() == {"ok": True}


async def test_bearer_middleware_passes_non_http_scope() -> None:
    seen: list[str] = []

    async def inner(scope, _receive, _send) -> None:
        seen.append(scope["type"])

    middleware = BearerAuthMiddleware(inner, ("tok",))
    await middleware({"type": "lifespan"}, None, None)  # type: ignore[arg-type]
    assert seen == ["lifespan"]


def test_bearer_middleware_rejects_empty_tokens() -> None:
    with pytest.raises(ValueError, match="at least one non-empty token"):
        BearerAuthMiddleware(_dummy_app(), ("", "   "))


def test_settings_parse_tokens_hosts_and_origins() -> None:
    settings = PingCodeSettings(
        _env_file=None,
        mcp_auth_token=" tok1 , tok2 , ",
        mcp_allowed_hosts="mcp.example.com, mcp.example.com:443 ,",
        mcp_allowed_origins="https://mcp.example.com, https://app.example.com",
    )
    assert settings.get_mcp_auth_tokens() == ("tok1", "tok2")
    assert settings.get_allowed_hosts() == ["mcp.example.com", "mcp.example.com:443"]
    assert settings.get_allowed_origins() == ["https://mcp.example.com", "https://app.example.com"]


def test_build_transport_security() -> None:
    empty_settings = PingCodeSettings(_env_file=None)
    assert build_transport_security(empty_settings) is None

    hosts_only = PingCodeSettings(
        _env_file=None,
        mcp_allowed_hosts="mcp.example.com, mcp.example.com:443",
    )
    sec_hosts = build_transport_security(hosts_only)
    assert sec_hosts is not None
    assert sec_hosts.enable_dns_rebinding_protection is True
    assert sec_hosts.validate_host is True
    assert sec_hosts.validate_origin is False
    assert sec_hosts.allowed_hosts == ["mcp.example.com", "mcp.example.com:443"]

    both = PingCodeSettings(
        _env_file=None,
        mcp_allowed_hosts="mcp.example.com",
        mcp_allowed_origins="https://mcp.example.com",
    )
    sec_both = build_transport_security(both)
    assert sec_both is not None
    assert sec_both.validate_host is True
    assert sec_both.validate_origin is True


def test_validate_http_auth_policy() -> None:
    no_token = PingCodeSettings(_env_file=None)
    with_token = PingCodeSettings(_env_file=None, mcp_auth_token="secret")

    with pytest.raises(PingCodeConfigError, match="PINGCODE_MCP_AUTH_TOKEN"):
        validate_http_auth_policy(no_token, host="0.0.0.0", allow_unauthenticated=False)

    validate_http_auth_policy(no_token, host="0.0.0.0", allow_unauthenticated=True)
    validate_http_auth_policy(with_token, host="0.0.0.0", allow_unauthenticated=False)
    validate_http_auth_policy(no_token, host="127.0.0.1", allow_unauthenticated=False)


async def test_create_streamable_http_app_integration() -> None:
    settings = PingCodeSettings(
        _env_file=None,
        mcp_auth_token="valid-mcp-token",
        mcp_allowed_hosts="mcp.example.com",
    )
    server = create_server(settings)
    app = create_streamable_http_app(server, settings, host="0.0.0.0")
    transport = httpx.ASGITransport(app=app)

    async with (
        server.session_manager.run(),
        httpx.AsyncClient(transport=transport, base_url="http://mcp.example.com") as client,
    ):
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        unauth = await client.post("/mcp", json={})
        assert unauth.status_code == 401
        assert unauth.headers["www-authenticate"] == "Bearer"

        bad_host = await client.post(
            "/mcp",
            headers={
                "Authorization": "Bearer valid-mcp-token",
                "Host": "evil.example.com",
            },
            json={},
        )
        assert bad_host.status_code == 421
