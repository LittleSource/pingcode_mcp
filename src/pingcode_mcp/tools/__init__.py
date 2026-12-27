"""MCP tool registrations for PingCode MCP."""

from pingcode_mcp.tools.auth_tools import register_auth_tools
from pingcode_mcp.tools.workitem_tools import register_workitem_tools

__all__ = ["register_auth_tools", "register_workitem_tools"]
