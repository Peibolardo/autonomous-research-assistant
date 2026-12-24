from typing import Any

from mcp.server import Server, ServerRequestContext
from mcp.types import CallToolRequestParams, CallToolResult, ListToolsResult, PaginatedRequestParams

from app.mcp.MCPToolHandlers import MCPToolHandlers

"""
Create the MCP server and connect its tool callbacks to the shared application handlers.
"""
def create_mcp_server(handlers: MCPToolHandlers) -> Server[Any]:

    """
    List tools from the shared registry initialized by FastAPI lifespan.
    """
    async def list_tools(
        _context: ServerRequestContext[Any], _params: PaginatedRequestParams | None,
    ) -> ListToolsResult:
        return await handlers.list_tools()

    """
    Forward the MCP tool name and arguments to the shared executor.
    """
    async def call_tool(
        _context: ServerRequestContext[Any], params: CallToolRequestParams,
    ) -> CallToolResult:
        return await handlers.call_tool(params)

    return Server(
        name="autonomous-research-assistant",
        version="0.1.0",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )