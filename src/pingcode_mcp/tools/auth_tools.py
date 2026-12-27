"""MCP tools for PingCode public cloud enterprise token authentication."""

from typing import Any

from mcp.server.mcpserver import Context, MCPServer


def _get_token_manager(ctx: Context):
    return ctx.request_context.lifespan_context.token_manager


def register_auth_tools(mcp: MCPServer) -> None:
    """Register enterprise token authentication tools on the MCPServer."""

    @mcp.tool()
    async def pingcode_get_auth_status(ctx: Context) -> dict[str, Any]:
        """获取当前 PingCode 公有云企业令牌鉴权状态（脱敏，不返回明文密钥或令牌）。"""
        return _get_token_manager(ctx).get_status()

    @mcp.tool()
    async def pingcode_refresh_token(ctx: Context) -> dict[str, Any]:
        """强制刷新 PingCode 公有云企业令牌（client_credentials），返回脱敏后的最新状态。"""
        token_manager = _get_token_manager(ctx)
        await token_manager.refresh()
        return {"refreshed": True, **token_manager.get_status()}
