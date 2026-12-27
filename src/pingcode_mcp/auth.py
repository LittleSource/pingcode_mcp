"""Enterprise token (OAuth2 client_credentials) manager for PingCode REST API V2."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from pingcode_mcp.config import PingCodeSettings
from pingcode_mcp.errors import PingCodeAuthError

DEFAULT_TOKEN_TTL_SECONDS = 30 * 24 * 3600
UNIX_TIMESTAMP_THRESHOLD = 1_000_000_000


@dataclass(frozen=True)
class TokenInfo:
    """Cached enterprise access token metadata."""

    access_token: str
    token_type: str
    expires_at: float


def _compute_expires_at(expires_in: int | float | str | None, now: float) -> float:
    """Convert PingCode ``expires_in`` to a Unix timestamp in seconds.

    PingCode REST API V2 docs show ``expires_in`` as a 10-digit Unix epoch timestamp
    (e.g. ``1577808000``), while some implementations may return a relative TTL in seconds.
    Values greater than ``1_000_000_000`` are treated as absolute Unix timestamps.
    """
    if expires_in is None:
        return now + DEFAULT_TOKEN_TTL_SECONDS
    try:
        value = float(expires_in)
    except (TypeError, ValueError):
        return now + DEFAULT_TOKEN_TTL_SECONDS

    if value > UNIX_TIMESTAMP_THRESHOLD:
        return value
    return now + max(value, 0.0)


def _extract_error_detail(response: httpx.Response) -> str:
    """Extract a sanitized error code/message from a token endpoint error response."""
    try:
        data = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"

    if isinstance(data, dict):
        code = data.get("code")
        message = data.get("message") or data.get("error_description") or data.get("error")
        parts: list[str] = [f"HTTP {response.status_code}"]
        if code is not None:
            parts.append(f"code={code}")
        if message:
            parts.append(str(message))
        return " - ".join(parts)

    return f"HTTP {response.status_code}"


class EnterpriseTokenManager:
    """Manages caching and concurrent refresh of PingCode V2 enterprise tokens."""

    def __init__(
        self,
        settings: PingCodeSettings,
        http_client: httpx.AsyncClient,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        self._clock = clock
        self._token: TokenInfo | None = None
        self._lock = asyncio.Lock()

    def is_token_valid(self) -> bool:
        """Return True if a cached token exists and is outside the refresh buffer window."""
        if self._token is None:
            return False
        refresh_at = self._token.expires_at - self._settings.token_refresh_buffer_seconds
        return self._clock() < refresh_at

    async def get_access_token(self) -> str:
        """Return a valid cached enterprise access token, fetching one if needed."""
        if self.is_token_valid():
            assert self._token is not None
            return self._token.access_token

        async with self._lock:
            if self.is_token_valid():
                assert self._token is not None
                return self._token.access_token
            token = await self._fetch_token_unlocked()
            return token.access_token

    async def refresh(self) -> TokenInfo:
        """Force-fetch a fresh enterprise access token."""
        async with self._lock:
            return await self._fetch_token_unlocked()

    async def _fetch_token_unlocked(self) -> TokenInfo:
        client_id, client_secret = self._settings.require_credentials()
        try:
            response = await self._http_client.get(
                "/v2/auth/token",
                params={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": client_secret,
                },
            )
        except httpx.TimeoutException:
            raise PingCodeAuthError(
                "Timed out while requesting PingCode enterprise token."
            ) from None
        except httpx.HTTPError:
            raise PingCodeAuthError(
                "Network error while requesting PingCode enterprise token."
            ) from None

        if response.status_code >= 400:
            detail = _extract_error_detail(response)
            raise PingCodeAuthError(f"Failed to obtain PingCode enterprise token ({detail}).")

        try:
            payload = response.json()
        except ValueError:
            raise PingCodeAuthError("PingCode token endpoint returned invalid JSON.") from None

        if not isinstance(payload, dict):
            raise PingCodeAuthError("PingCode token endpoint returned unexpected response format.")

        access_token = payload.get("access_token")
        if not isinstance(access_token, str) or not access_token.strip():
            raise PingCodeAuthError(
                "PingCode token response did not include a valid access_token."
            )

        token_type_raw = payload.get("token_type")
        token_type = (
            token_type_raw.strip()
            if isinstance(token_type_raw, str) and token_type_raw.strip()
            else "Bearer"
        )
        expires_at = _compute_expires_at(payload.get("expires_in"), self._clock())

        token = TokenInfo(
            access_token=access_token.strip(),
            token_type=token_type,
            expires_at=expires_at,
        )
        self._token = token
        return token

    def get_status(self) -> dict[str, Any]:
        """Return sanitized authentication status (never exposes secrets or tokens)."""
        return {
            "auth_mode": "client_credentials",
            "api_base_url": self._settings.api_base_url,
            "credentials_configured": self._settings.has_credentials(),
            "has_token": self._token is not None,
            "token_type": self._token.token_type if self._token else None,
            "expires_at": int(self._token.expires_at) if self._token else None,
            "is_valid": self.is_token_valid(),
        }
