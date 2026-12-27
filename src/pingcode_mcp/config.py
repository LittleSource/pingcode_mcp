"""Configuration settings for PingCode MCP (public cloud + enterprise token)."""

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from pingcode_mcp.errors import PingCodeConfigError

PUBLIC_CLOUD_API_BASE_URL = "https://open.pingcode.com"


class PingCodeSettings(BaseSettings):
    """Runtime settings loaded from environment variables (prefix ``PINGCODE_``) or ``.env``."""

    model_config = SettingsConfigDict(
        env_prefix="PINGCODE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    api_base_url: str = PUBLIC_CLOUD_API_BASE_URL
    client_id: str | None = None
    client_secret: SecretStr | None = None
    timeout_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=2, ge=0)
    max_retry_wait_seconds: float = Field(default=15.0, ge=0)
    token_refresh_buffer_seconds: int = Field(default=300, ge=0)
    # Optional inbound security settings for streamable-http transport
    mcp_auth_token: SecretStr | None = None
    mcp_allowed_hosts: str | None = None
    mcp_allowed_origins: str | None = None

    @field_validator("api_base_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned:
            raise ValueError("api_base_url must not be empty")
        return cleaned

    @field_validator("client_id")
    @classmethod
    def _normalize_client_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    def has_credentials(self) -> bool:
        """Return whether both client_id and client_secret are configured and non-blank."""
        if not self.client_id or self.client_secret is None:
            return False
        return bool(self.client_secret.get_secret_value().strip())

    def require_credentials(self) -> tuple[str, str]:
        """Return ``(client_id, client_secret)`` or raise :class:`PingCodeConfigError`."""
        missing: list[str] = []
        if not self.client_id:
            missing.append("PINGCODE_CLIENT_ID")
        secret_value = (
            self.client_secret.get_secret_value().strip()
            if self.client_secret is not None
            else ""
        )
        if not secret_value:
            missing.append("PINGCODE_CLIENT_SECRET")

        if missing:
            raise PingCodeConfigError(
                f"Missing required PingCode enterprise token credentials: {', '.join(missing)}."
            )
        assert self.client_id is not None
        return self.client_id, secret_value

    def get_mcp_auth_tokens(self) -> tuple[str, ...]:
        """Return configured inbound Bearer tokens (comma-separated for rotation)."""
        if self.mcp_auth_token is None:
            return ()
        raw = self.mcp_auth_token.get_secret_value()
        return tuple(part.strip() for part in raw.split(",") if part.strip())

    def get_allowed_hosts(self) -> list[str]:
        """Return configured allowed Host header values for DNS rebinding protection."""
        if not self.mcp_allowed_hosts:
            return []
        return [part.strip() for part in self.mcp_allowed_hosts.split(",") if part.strip()]

    def get_allowed_origins(self) -> list[str]:
        """Return configured allowed Origin header values for DNS rebinding protection."""
        if not self.mcp_allowed_origins:
            return []
        return [part.strip() for part in self.mcp_allowed_origins.split(",") if part.strip()]
