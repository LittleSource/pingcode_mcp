"""FastMCP server entrypoint for pingcode_mcp."""

import argparse
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
import uvicorn
from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from pingcode_mcp.auth import EnterpriseTokenManager
from pingcode_mcp.client import PingCodeClient
from pingcode_mcp.config import PingCodeSettings
from pingcode_mcp.errors import PingCodeConfigError
from pingcode_mcp.http_auth import (
    BearerAuthMiddleware,
    build_transport_security,
    is_loopback_host,
)
from pingcode_mcp.tools import register_auth_tools, register_workitem_tools

logger = logging.getLogger(__name__)


@dataclass
class AppContext:
    """Shared runtime dependencies injected into MCP tool contexts."""

    settings: PingCodeSettings
    http_client: httpx.AsyncClient
    token_manager: EnterpriseTokenManager
    client: PingCodeClient


def create_server(settings: PingCodeSettings | None = None) -> MCPServer:
    """Create and configure the PingCode MCPServer instance."""

    @asynccontextmanager
    async def app_lifespan(_server: MCPServer) -> AsyncIterator[AppContext]:
        resolved_settings = settings if settings is not None else PingCodeSettings()
        http_client = httpx.AsyncClient(
            base_url=resolved_settings.api_base_url,
            timeout=resolved_settings.timeout_seconds,
        )
        token_manager = EnterpriseTokenManager(resolved_settings, http_client)
        client = PingCodeClient(resolved_settings, http_client, token_manager)
        try:
            yield AppContext(
                settings=resolved_settings,
                http_client=http_client,
                token_manager=token_manager,
                client=client,
            )
        finally:
            await http_client.aclose()

    mcp = MCPServer(
        "pingcode-mcp",
        instructions=(
            "PingCode REST API V2 MCP Server (public cloud enterprise token auth "
            "and the 9 core Manage Work Items tools)."
        ),
        lifespan=app_lifespan,
    )
    register_auth_tools(mcp)
    register_workitem_tools(mcp)

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    return mcp


def validate_http_auth_policy(
    settings: PingCodeSettings,
    *,
    host: str,
    allow_unauthenticated: bool,
) -> None:
    """Enforce inbound Bearer token auth on non-loopback streamable-http binds."""
    if settings.get_mcp_auth_tokens():
        return
    if not is_loopback_host(host) and not allow_unauthenticated:
        raise PingCodeConfigError(
            "Refusing to bind streamable-http to non-loopback host "
            f"'{host}' without PINGCODE_MCP_AUTH_TOKEN. "
            "Set PINGCODE_MCP_AUTH_TOKEN or pass --allow-unauthenticated explicitly."
        )
    logger.warning(
        "streamable-http is running without inbound Bearer auth (host=%s). "
        "Set PINGCODE_MCP_AUTH_TOKEN before exposing this service beyond localhost.",
        host,
    )


def create_streamable_http_app(
    server: MCPServer,
    settings: PingCodeSettings,
    *,
    host: str = "127.0.0.1",
) -> ASGIApp:
    """Build the ASGI app for streamable-http with optional Bearer auth and Host/Origin checks."""
    transport_security = build_transport_security(settings)
    app: ASGIApp = server.streamable_http_app(
        host=host,
        transport_security=transport_security,
    )
    tokens = settings.get_mcp_auth_tokens()
    if tokens:
        app = BearerAuthMiddleware(app, tokens)
    return app


def _configure_logging() -> None:
    """Direct logs strictly to stderr and suppress HTTP request URL logs containing secrets."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def main() -> None:
    """CLI entrypoint for ``pingcode-mcp``."""
    parser = argparse.ArgumentParser(
        prog="pingcode-mcp",
        description="MCP server wrapping PingCode REST API V2 (public cloud enterprise token).",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport protocol (default: stdio).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host for streamable-http transport (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Bind port for streamable-http transport (default: 8000).",
    )
    parser.add_argument(
        "--allow-unauthenticated",
        action="store_true",
        help="Allow streamable-http on non-loopback hosts without PINGCODE_MCP_AUTH_TOKEN.",
    )
    args = parser.parse_args()

    _configure_logging()
    settings = PingCodeSettings()
    server = create_server(settings)
    if args.transport == "streamable-http":
        try:
            validate_http_auth_policy(
                settings,
                host=args.host,
                allow_unauthenticated=args.allow_unauthenticated,
            )
        except PingCodeConfigError as exc:
            logger.error("%s", exc)
            sys.exit(2)
        app = create_streamable_http_app(server, settings, host=args.host)
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    else:
        server.run(transport="stdio")


if __name__ == "__main__":
    main()
