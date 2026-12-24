from typing import Any

from mcp import Client
from mcp.types import CallToolResult, Tool

from app.mcp.MCPServerRegistry import MCPServerRegistry

"""
Discover and call tools on external MCP servers configured in the registry.
"""
class MCPClient:

    """
    Keep the registry used to resolve server names.
    """
    def __init__(self, mcp_registry: MCPServerRegistry) -> None:

        # Initialize registry
        self.mcp_registry = mcp_registry

    """
    Resolve the server by name and collect its tools across all response pages.
    """
    async def list_tools(self, server_name: str,) -> list[Tool]:

        server = self.mcp_registry.get_servers(server_name)

        # Initialize to receive the tools
        tools: list[Tool] = []

        async with Client(server.url) as client:
            cursor: str | None = None

            while True:

                result = await client.list_tools(cursor=cursor)
                tools.extend(result.tools)
                cursor = result.next_cursor

                if cursor is None:
                    break

        return tools

    """
    Resolve the server by name and call the requested tool with its arguments.
    """
    async def call_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> CallToolResult:

        server = self.mcp_registry.get_servers(server_name)

        async with Client(server.url) as client:
            return await client.call_tool(tool_name, arguments)


    """
    Create an SDK client for a configured server without opening the connection.
    """
    def _create_client(self, server_name: str) -> Client:
        return Client(self.mcp_registry.get_servers(server_name).url)
