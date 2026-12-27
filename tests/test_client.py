"""Unit tests for PingCodeClient HTTP behaviors (auth, 401 retry, 429 backoff, errors)."""

import httpx
import pytest
import respx

from pingcode_mcp.auth import EnterpriseTokenManager
from pingcode_mcp.client import PingCodeClient
from pingcode_mcp.config import PingCodeSettings
from pingcode_mcp.errors import PingCodeAPIError, PingCodeRateLimitError


def _make_settings(**overrides) -> PingCodeSettings:
    defaults = {
        "_env_file": None,
        "client_id": "cid",
        "client_secret": "csec",
        "max_retries": 2,
        "max_retry_wait_seconds": 10.0,
    }
    defaults.update(overrides)
    return PingCodeSettings(**defaults)


@respx.mock
async def test_bearer_header_and_bool_params_and_encoding() -> None:
    respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(
            200, json={"access_token": "tok-abc", "token_type": "Bearer", "expires_in": 3600}
        )
    )
    route = respx.get("https://open.pingcode.com/v2/pjm/workitems/SCR%2F5").mock(
        return_value=httpx.Response(200, json={"id": "wi-1"})
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as http:
        settings = _make_settings()
        mgr = EnterpriseTokenManager(settings, http)
        client = PingCodeClient(settings, http, mgr)
        data = await client.get_workitem(
            "SCR/5",
            params={"include_deleted": True, "include_archived": False, "empty": None},
        )

    assert data == {"id": "wi-1"}
    req = route.calls[0].request
    assert req.headers["authorization"] == "Bearer tok-abc"
    assert req.url.params["include_deleted"] == "true"
    assert req.url.params["include_archived"] == "false"
    assert "empty" not in req.url.params


@respx.mock
async def test_401_refreshes_once_and_retries() -> None:
    token_route = respx.get("https://open.pingcode.com/v2/auth/token").mock(
        side_effect=[
            httpx.Response(
                200, json={"access_token": "old-tok", "token_type": "Bearer", "expires_in": 3600}
            ),
            httpx.Response(
                200, json={"access_token": "new-tok", "token_type": "Bearer", "expires_in": 3600}
            ),
        ]
    )
    api_route = respx.get("https://open.pingcode.com/v2/pjm/workitems").mock(
        side_effect=[
            httpx.Response(401, json={"code": "100002", "message": "token expired"}),
            httpx.Response(200, json={"values": [], "total": 0}),
        ]
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as http:
        settings = _make_settings()
        mgr = EnterpriseTokenManager(settings, http)
        client = PingCodeClient(settings, http, mgr)
        res = await client.list_workitems()

    assert res == {"values": [], "total": 0}
    assert token_route.call_count == 2
    assert api_route.call_count == 2
    assert api_route.calls[0].request.headers["authorization"] == "Bearer old-tok"
    assert api_route.calls[1].request.headers["authorization"] == "Bearer new-tok"


@respx.mock
async def test_401_twice_raises_api_error() -> None:
    respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(
            200, json={"access_token": "tok", "token_type": "Bearer", "expires_in": 3600}
        )
    )
    respx.get("https://open.pingcode.com/v2/pjm/workitems").mock(
        return_value=httpx.Response(401, json={"code": "100002", "message": "unauthorized"})
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as http:
        settings = _make_settings()
        mgr = EnterpriseTokenManager(settings, http)
        client = PingCodeClient(settings, http, mgr)
        with pytest.raises(PingCodeAPIError) as exc_info:
            await client.list_workitems()

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "100002"


@respx.mock
async def test_429_retries_with_backoff() -> None:
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(
            200, json={"access_token": "tok", "token_type": "Bearer", "expires_in": 3600}
        )
    )
    api_route = respx.get("https://open.pingcode.com/v2/pjm/workitems").mock(
        side_effect=[
            httpx.Response(
                429,
                headers={"X-RateLimit-Retry-After": "2.5", "X-RateLimit-Reason": "pingcode-burst"},
                json={"code": "100038", "message": "rate limited"},
            ),
            httpx.Response(200, json={"values": [], "total": 0}),
        ]
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as http:
        settings = _make_settings()
        mgr = EnterpriseTokenManager(settings, http)
        client = PingCodeClient(settings, http, mgr, sleep=fake_sleep)
        res = await client.list_workitems()

    assert res == {"values": [], "total": 0}
    assert slept == [2.5]
    assert api_route.call_count == 2


@respx.mock
async def test_429_exceeds_max_wait_raises_rate_limit_error() -> None:
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(
            200, json={"access_token": "tok", "token_type": "Bearer", "expires_in": 3600}
        )
    )
    respx.get("https://open.pingcode.com/v2/pjm/workitems").mock(
        return_value=httpx.Response(
            429,
            headers={"X-RateLimit-Retry-After": "50", "X-RateLimit-Reason": "pingcode-team"},
            json={"code": "100038", "message": "rate limited"},
        )
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as http:
        settings = _make_settings(max_retry_wait_seconds=15.0)
        mgr = EnterpriseTokenManager(settings, http)
        client = PingCodeClient(settings, http, mgr, sleep=fake_sleep)
        with pytest.raises(PingCodeRateLimitError) as exc_info:
            await client.list_workitems()

    assert slept == []
    assert exc_info.value.retry_after == 50.0
    assert exc_info.value.reason == "pingcode-team"


@respx.mock
async def test_non_2xx_parses_pingcode_error() -> None:
    respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(
            200, json={"access_token": "tok", "token_type": "Bearer", "expires_in": 3600}
        )
    )
    respx.get("https://open.pingcode.com/v2/pjm/workitems/missing").mock(
        return_value=httpx.Response(404, json={"code": "404001", "message": "workitem not found"})
    )

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as http:
        settings = _make_settings()
        mgr = EnterpriseTokenManager(settings, http)
        client = PingCodeClient(settings, http, mgr)
        with pytest.raises(PingCodeAPIError) as exc_info:
            await client.get_workitem("missing")

    assert exc_info.value.status_code == 404
    assert exc_info.value.code == "404001"
    assert "workitem not found" in str(exc_info.value)
