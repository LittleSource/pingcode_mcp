"""FastMCP server entrypoint for pingcode_mcp."""

import argparse
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
from mcp.server.mcpserver import MCPServer

from pingcode_mcp.auth import EnterpriseTokenManager
from pingcode_mcp.client import PingCodeClient
from pingcode_mcp.config import PingCodeSettings
from pingcode_mcp.tools import register_auth_tools, register_workitem_tools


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
    return mcp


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
    args = parser.parse_args()

    _configure_logging()
    server = create_server()
    if args.transport == "streamable-http":
        server.run(transport="streamable-http", host=args.host, port=args.port)
    else:
        server.run(transport="stdio")


if __name__ == "__main__":
    main()
