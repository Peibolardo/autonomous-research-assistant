from typing import Any

from mcp.types import Tool
from pydantic import TypeAdapter

from app.tools.base.BaseTool import BaseTool
from app.exceptions.custom_exceptions.ToolsExceptions import (
    ToolExecutionError,
)
from app.tools.implementations.mcp_tool.MCPToolParameters import MCPToolParameters

"""
Hold the server identity and input schema for a remote MCP tool.
"""
class MCPTool(BaseTool[MCPToolParameters]):
    
    parameters = MCPToolParameters
    strict = False

    """
    Keep the remote name and distinguish tools locally by prefixing the server name.
    """
    def __init__(self, server_name: str, tool: Tool) -> None:

        self.server_name = server_name
        self.remote_tool_name = tool.name

        self.name = f"{server_name}__{tool.name}"
        self.description = tool.description or tool.name
        self.input_schema = tool.input_schema


    def get_input_schema(self) -> dict[str, Any]:

        return self.input_schema


    def validate_arguments(self, arguments: str) -> MCPToolParameters:

        parsed_arguments = TypeAdapter(
            dict[str, Any]
        ).validate_json(arguments)

        return MCPToolParameters(
            arguments=parsed_arguments
        )


    async def execute( arguments: MCPToolParameters) -> str:

        raise ToolExecutionError(
            "Remote MCP tool execution is not implemented yet."
        )