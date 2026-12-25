from mcp.types import Tool

from app.tools.base.BaseTool import BaseTool
from app.tools.base.ToolParameters import ToolParameters

"""
Hold the server identity and input schema for a remote MCP tool.
"""
class MCPTool(BaseTool[ToolParameters]):

    """
    Keep the remote name and distinguish tools locally by prefixing the server name.
    """
    def __init__(self, server_name: str, tool: Tool) -> None:

        self.server_name = server_name
        self.remote_tool_name = tool.name

        self.name = f"{server_name}__{tool.name}"
        self.description = tool.description or tool.name
        self.input_schema = tool.input_schema