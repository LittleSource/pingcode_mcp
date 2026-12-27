"""Structured exception hierarchy for PingCode MCP."""

from typing import Any


class PingCodeError(Exception):
    """Base exception for all PingCode MCP errors."""


class PingCodeConfigError(PingCodeError):
    """Raised when required PingCode configuration is missing or invalid."""


class PingCodeAuthError(PingCodeError):
    """Raised when enterprise token acquisition or refresh fails.

    Messages MUST never contain raw client secrets, access tokens, or token request URLs.
    """


class PingCodeRateLimitError(PingCodeError):
    """Raised when PingCode returns HTTP 429 and retry is skipped or exhausted."""

    def __init__(
        self,
        message: str,
        *,
        retry_after: float | None = None,
        reason: str | None = None,
        status_code: int = 429,
    ) -> None:
        super().__init__(message)
        self.retry_after = retry_after
        self.reason = reason
        self.status_code = status_code


class PingCodeAPIError(PingCodeError):
    """Raised when PingCode returns a non-2xx API response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        code: str | None = None,
        response_body: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.response_body = response_body
