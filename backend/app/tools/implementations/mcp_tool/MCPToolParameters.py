from typing import Any

from app.tools.base.ToolParameters import ToolParameters

"""
Carry the argument object passed to the remote MCP tool.
"""
class MCPToolParameters(ToolParameters):

    arguments: dict[str, Any]