"""Async HTTP client wrapper for PingCode REST API V2."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import httpx

from pingcode_mcp.auth import EnterpriseTokenManager
from pingcode_mcp.config import PingCodeSettings
from pingcode_mcp.errors import PingCodeAPIError, PingCodeRateLimitError


def _encode_path_segment(value: str) -> str:
    """Percent-encode a single URL path segment."""
    return quote(str(value), safe="")


def _clean_params(params: dict[str, Any] | None) -> dict[str, Any] | None:
    """Drop None values and serialize booleans as lowercase strings."""
    if not params:
        return None
    cleaned: dict[str, Any] = {}
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, bool):
            cleaned[key] = "true" if value else "false"
        else:
            cleaned[key] = value
    return cleaned or None


def _parse_retry_after(header_value: str | None) -> float:
    """Parse ``X-RateLimit-Retry-After`` seconds, defaulting to 1.0."""
    if header_value is None:
        return 1.0
    try:
        parsed = float(header_value.strip())
    except ValueError:
        return 1.0
    return max(parsed, 0.0)


def _parse_error_response(response: httpx.Response) -> tuple[str | None, str, Any]:
    """Extract ``(code, message, body)`` from a PingCode error response."""
    try:
        body: Any = response.json()
    except ValueError:
        text = response.text.strip()
        return None, text or f"HTTP {response.status_code}", text or None

    if isinstance(body, dict):
        code_raw = body.get("code")
        code = str(code_raw) if code_raw is not None else None
        message = str(body.get("message") or f"HTTP {response.status_code}")
        return code, message, body

    return None, f"HTTP {response.status_code}", body


class PingCodeClient:
    """High-level async client for PingCode REST API V2 work item endpoints."""

    def __init__(
        self,
        settings: PingCodeSettings,
        http_client: httpx.AsyncClient,
        token_manager: EnterpriseTokenManager,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        self._token_manager = token_manager
        self._sleep = sleep

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        """Execute an authenticated PingCode V2 API request with 401 and 429 handling."""
        cleaned_params = _clean_params(params)
        auth_retried = False
        rate_limit_attempts = 0

        while True:
            token = await self._token_manager.get_access_token()
            headers = {"Authorization": f"Bearer {token}"}

            try:
                response = await self._http_client.request(
                    method=method,
                    url=path,
                    params=cleaned_params,
                    json=json_body,
                    headers=headers,
                )
            except httpx.TimeoutException as exc:
                raise PingCodeAPIError(
                    f"Request to PingCode timed out ({method} {path}).",
                    status_code=504,
                ) from exc
            except httpx.HTTPError as exc:
                raise PingCodeAPIError(
                    f"Network error communicating with PingCode ({method} {path}): {exc}",
                    status_code=502,
                ) from exc

            if response.status_code == 401 and not auth_retried:
                auth_retried = True
                await self._token_manager.refresh()
                continue

            if response.status_code == 429:
                retry_after = _parse_retry_after(response.headers.get("X-RateLimit-Retry-After"))
                reason = response.headers.get("X-RateLimit-Reason")
                if (
                    rate_limit_attempts < self._settings.max_retries
                    and retry_after <= self._settings.max_retry_wait_seconds
                ):
                    rate_limit_attempts += 1
                    await self._sleep(retry_after)
                    continue
                detail = f"PingCode rate limit exceeded (retry_after={retry_after}s"
                if reason:
                    detail += f", reason={reason}"
                detail += ")."
                raise PingCodeRateLimitError(
                    detail,
                    retry_after=retry_after,
                    reason=reason,
                )

            if response.status_code >= 400:
                code, message, body = _parse_error_response(response)
                raise PingCodeAPIError(
                    f"PingCode API error ({response.status_code}, code={code}): {message}",
                    status_code=response.status_code,
                    code=code,
                    response_body=body,
                )

            if response.status_code == 204 or not response.content:
                return None

            return response.json()

    # --- Manage Work Items (9 core PingCode REST API V2 endpoints) ---

    async def create_workitem(self, body: dict[str, Any]) -> Any:
        """POST /v2/pjm/workitems"""
        return await self.request("POST", "/v2/pjm/workitems", json_body=body)

    async def get_workitem(
        self,
        workitem_id: str,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """GET /v2/pjm/workitems/{workitem_id}"""
        encoded_id = _encode_path_segment(workitem_id)
        return await self.request("GET", f"/v2/pjm/workitems/{encoded_id}", params=params)

    async def bulk_get_workitems(self, body: dict[str, Any]) -> Any:
        """POST /v2/pjm/workitems/bulk/get"""
        return await self.request("POST", "/v2/pjm/workitems/bulk/get", json_body=body)

    async def update_workitem(self, workitem_id: str, body: dict[str, Any]) -> Any:
        """PATCH /v2/pjm/workitems/{workitem_id}"""
        encoded_id = _encode_path_segment(workitem_id)
        return await self.request("PATCH", f"/v2/pjm/workitems/{encoded_id}", json_body=body)

    async def bulk_set_workitem_property(self, body: dict[str, Any]) -> Any:
        """POST /v2/pjm/workitems/bulk/set"""
        return await self.request("POST", "/v2/pjm/workitems/bulk/set", json_body=body)

    async def list_workitems(self, params: dict[str, Any] | None = None) -> Any:
        """GET /v2/pjm/workitems"""
        return await self.request("GET", "/v2/pjm/workitems", params=params)

    async def search_workitems(self, body: dict[str, Any]) -> Any:
        """POST /v2/pjm/workitems/search"""
        return await self.request("POST", "/v2/pjm/workitems/search", json_body=body)

    async def archive_workitem(self, workitem_id: str) -> Any:
        """POST /v2/pjm/workitems/{workitem_id}/archive"""
        encoded_id = _encode_path_segment(workitem_id)
        return await self.request("POST", f"/v2/pjm/workitems/{encoded_id}/archive")

    async def delete_workitem(self, workitem_id: str) -> Any:
        """DELETE /v2/pjm/workitems/{workitem_id}"""
        encoded_id = _encode_path_segment(workitem_id)
        return await self.request("DELETE", f"/v2/pjm/workitems/{encoded_id}")
