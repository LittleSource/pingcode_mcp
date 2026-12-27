"""Unit tests for EnterpriseTokenManager."""

import asyncio

import httpx
import pytest
import respx

from pingcode_mcp.auth import EnterpriseTokenManager
from pingcode_mcp.config import PingCodeSettings
from pingcode_mcp.errors import PingCodeAuthError


def _make_settings(**overrides) -> PingCodeSettings:
    defaults = {
        "_env_file": None,
        "client_id": "test-client-id",
        "client_secret": "super-secret-value",
        "token_refresh_buffer_seconds": 300,
    }
    defaults.update(overrides)
    return PingCodeSettings(**defaults)


@respx.mock
async def test_fetch_and_cache_token_unix_timestamp() -> None:
    now = 1_700_000_000.0
    expires_at = now + 7200
    route = respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "tok-123",
                "token_type": "Bearer",
                "expires_in": int(expires_at),
            },
        )
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as client:
        mgr = EnterpriseTokenManager(_make_settings(), client, clock=lambda: now)
        tok1 = await mgr.get_access_token()
        tok2 = await mgr.get_access_token()

    assert tok1 == "tok-123"
    assert tok2 == "tok-123"
    assert route.call_count == 1
    req = route.calls[0].request
    assert req.url.params["grant_type"] == "client_credentials"
    assert req.url.params["client_id"] == "test-client-id"
    assert req.url.params["client_secret"] == "super-secret-value"


@respx.mock
async def test_relative_expires_in_and_proactive_refresh() -> None:
    current = [1_700_000_000.0]
    route = respx.get("https://open.pingcode.com/v2/auth/token").mock(
        side_effect=[
            httpx.Response(
                200,
                json={"access_token": "tok-1", "token_type": "Bearer", "expires_in": 600},
            ),
            httpx.Response(
                200,
                json={"access_token": "tok-2", "token_type": "Bearer", "expires_in": 600},
            ),
        ]
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as client:
        mgr = EnterpriseTokenManager(_make_settings(), client, clock=lambda: current[0])
        assert await mgr.get_access_token() == "tok-1"
        current[0] += 299
        assert await mgr.get_access_token() == "tok-1"
        current[0] += 2  # inside 300s refresh buffer
        assert await mgr.get_access_token() == "tok-2"

    assert route.call_count == 2


@respx.mock
async def test_concurrent_requests_fetch_once() -> None:
    now = 1_700_000_000.0
    route = respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(
            200,
            json={"access_token": "tok-shared", "token_type": "Bearer", "expires_in": 3600},
        )
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as client:
        mgr = EnterpriseTokenManager(_make_settings(), client, clock=lambda: now)
        tokens = await asyncio.gather(*[mgr.get_access_token() for _ in range(5)])

    assert tokens == ["tok-shared"] * 5
    assert route.call_count == 1


@respx.mock
async def test_status_is_sanitized() -> None:
    now = 1_700_000_000.0
    respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "secret-access-token",
                "token_type": "Bearer",
                "expires_in": 3600,
            },
        )
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as client:
        mgr = EnterpriseTokenManager(_make_settings(), client, clock=lambda: now)
        await mgr.get_access_token()
        status = mgr.get_status()

    assert status["auth_mode"] == "client_credentials"
    assert status["credentials_configured"] is True
    assert status["has_token"] is True
    assert status["is_valid"] is True
    assert status["expires_at"] == int(now + 3600)
    serialized = str(status)
    assert "secret-access-token" not in serialized
    assert "super-secret-value" not in serialized


@respx.mock
async def test_auth_error_never_leaks_secret() -> None:
    respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(401, json={"code": "100001", "message": "invalid credentials"})
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as client:
        mgr = EnterpriseTokenManager(_make_settings(), client)
        with pytest.raises(PingCodeAuthError) as exc_info:
            await mgr.get_access_token()

    msg = str(exc_info.value)
    assert "super-secret-value" not in msg
    assert "100001" in msg


@respx.mock
async def test_missing_access_token_raises_auth_error() -> None:
    respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(200, json={"token_type": "Bearer"})
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as client:
        mgr = EnterpriseTokenManager(_make_settings(), client)
        with pytest.raises(PingCodeAuthError, match="access_token"):
            await mgr.get_access_token()
