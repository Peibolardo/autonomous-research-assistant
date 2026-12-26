import json
from typing import Any

from mcp.types import CallToolResult, TextContent, Tool
from pydantic import TypeAdapter

from app.exceptions.custom_exceptions.ToolsExceptions import (
    ToolExecutionError,
)
from app.mcp.client.MCPClient import MCPClient
from app.tools.base.BaseTool import BaseTool
from app.tools.implementations.mcp_tool.MCPToolParameters import MCPToolParameters

"""
Expose a remote MCP tool under a local name and forward calls to its server.
"""
class MCPTool(BaseTool[MCPToolParameters]):
    
    parameters = MCPToolParameters
    # Remote schemas can use features outside OpenAI's strict schema subset.
    strict = False

    """
    Keep the client and remote schema. Prefix the local tool name with its server name.
    """
    def __init__(self, server_name: str, tool: Tool, mcp_client: MCPClient) -> None:

        self.server_name = server_name
        self.remote_tool_name = tool.name

        self.name = f"{server_name}__{tool.name}"
        self.description = tool.description or tool.name
        self.input_schema = tool.input_schema

        self.mcp_client = mcp_client

    """
    Return the input schema advertised by the remote MCP tool.
    """
    def get_input_schema(self) -> dict[str, Any]:

        return self.input_schema


    """
    Parse the arguments as a JSON object and wrap them for execution. Leave
    schema-specific validation to the remote server.
    """
    def validate_arguments(self, arguments: str) -> MCPToolParameters:

        parsed_arguments = TypeAdapter(
            dict[str, Any]
        ).validate_json(arguments)

        return MCPToolParameters(
            arguments=parsed_arguments
        )


    """
    Call the remote tool by its original name and normalize a successful result.
    Report remote execution and connection errors as ToolExecutionError.
    """
    async def execute(self, arguments: MCPToolParameters) -> str:

        try:
            result = await self.mcp_client.call_tool(self.server_name, self.remote_tool_name, arguments.arguments)

            if result.is_error:
                raise ToolExecutionError("Remote MCP tool execution failed.")

            return self._normalize_result(result)

        except OSError as exc:
            raise ToolExecutionError("Unable to call the tool on the MCP server.") from exc


    """
    Prefer structured content and otherwise join the text blocks.
    Wrap the result in a JSON content field so the executor can truncate it.
    """
    def _normalize_result(self, result: CallToolResult) -> str:

        if result.structured_content is not None:
            content = json.dumps(result.structured_content, ensure_ascii=False,)

        else:

            text_blocks = [
                block.text
                for block in result.content
                if isinstance(block, TextContent)
            ]

            if result.content and not text_blocks:
                raise ToolExecutionError("Unsupported MCP response content type.")

            content = "\n".join(text_blocks)

        return json.dumps(
            {"content": content},
            ensure_ascii=False,
        )
