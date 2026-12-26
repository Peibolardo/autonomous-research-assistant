import json
import logging
from uuid import uuid4

from mcp import MCPError
from mcp.types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    TextContent,
    Tool,
)

from app.dto.tools.ToolCall import ToolCall
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry

"""
Expose tools from the shared ARA registry to inbound MCP clients.
"""
class MCPToolHandlers:

    logger = logging.getLogger(__name__)

    """
    Keep the shared registry and executor and set the output token limit for MCP calls.
    """
    def __init__(self, registry: ToolRegistry, executor: ToolExecutor) -> None:

        self.registry = registry
        self.executor = executor

        self.MAX_TOOL_OUTPUT_TOKENS = 4000


    """
    Convert each registered tool definition and its JSON parameter schema to the MCP format.
    """
    async def list_tools(self) -> ListToolsResult:

        # Initialize the MCP tool list
        tools: list[Tool] = []

        # Reuse the shared definitions exposed to the model.
        for tool in self.registry.get_definitions():

            # Map the tools to the MCP tool list
            tools.append(
                Tool(
                    name=tool["name"],
                    description=tool.get("description"),
                    input_schema=tool.get("parameters") or {},
                ))

        return ListToolsResult(tools=tools)


    """
    Reject unknown tools and execute known tools through ToolExecutor. Return
    the output or public error as MCP text content with the matching error flag.
    """
    async def call_tool(self, params: CallToolRequestParams) -> CallToolResult:

        # Check that the requested tool name is registered
        if params.name not in self.registry.tools:
            raise MCPError(INVALID_PARAMS, f"Unknown tool: {params.name}")

        # Use the same tool call format as the agent so validation runs through ToolExecutor.
        tool = ToolCall(
            call_id=str(uuid4()),
            name=params.name,
            arguments=json.dumps(params.arguments or {})
        )

        result = await self.executor.execute_tool(tool, self.MAX_TOOL_OUTPUT_TOKENS)

        content = result.output if result.success else result.error

        return CallToolResult(
            content=[
                TextContent(
                    type="text",
                    text=content or "",
                )
            ],
            is_error=not result.success,
        )
