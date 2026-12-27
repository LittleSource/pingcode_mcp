"""Unit tests for PingCodeSettings and logging configuration."""

import logging

import pytest

from pingcode_mcp.config import PUBLIC_CLOUD_API_BASE_URL, PingCodeSettings
from pingcode_mcp.errors import PingCodeConfigError
from pingcode_mcp.server import _configure_logging


def test_default_public_cloud_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PINGCODE_API_BASE_URL", raising=False)
    monkeypatch.delenv("PINGCODE_CLIENT_ID", raising=False)
    monkeypatch.delenv("PINGCODE_CLIENT_SECRET", raising=False)
    settings = PingCodeSettings(_env_file=None)
    assert settings.api_base_url == PUBLIC_CLOUD_API_BASE_URL
    assert settings.has_credentials() is False


def test_strip_trailing_slash() -> None:
    settings = PingCodeSettings(
        _env_file=None,
        api_base_url="https://open.pingcode.com///",
        client_id="  cid  ",
        client_secret="sec",
    )
    assert settings.api_base_url == "https://open.pingcode.com"
    assert settings.require_credentials() == ("cid", "sec")


def test_require_credentials_raises_when_missing() -> None:
    settings = PingCodeSettings(_env_file=None, client_id=None, client_secret=None)
    with pytest.raises(PingCodeConfigError, match="PINGCODE_CLIENT_ID"):
        settings.require_credentials()

    settings_no_secret = PingCodeSettings(_env_file=None, client_id="cid", client_secret="   ")
    with pytest.raises(PingCodeConfigError, match="PINGCODE_CLIENT_SECRET"):
        settings_no_secret.require_credentials()


def test_configure_logging_suppresses_http_url_logs() -> None:
    _configure_logging()
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
