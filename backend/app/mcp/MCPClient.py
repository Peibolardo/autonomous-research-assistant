from typing import Any

from mcp import Client
from mcp.types import CallToolResult, Tool

from app.mcp.MCPServerRegistry import MCPServerRegistry


class MCPClient:

    def __init__(self, mcp_registry: MCPServerRegistry) -> None:

        # Initialize registry
        self.mcp_registry = mcp_registry

    async def list_tools(self, server_url: str,) -> list[Tool]:

        # Initialize to receive the tools
        tools: list[Tool] = []

        async with Client(server_url) as client:
            cursor: str | None = None

            while True:

                result = await client.list_tools(cursor=cursor)
                tools.extend(result.tools)
                cursor = result.next_cursor

                if cursor is None:
                    break

        return tools

    async def call_tool(self, server_url: str, tool_name: str, arguments: dict[str, Any]) -> CallToolResult:

        async with Client(server_url) as client:
            return await client.call_tool(tool_name, arguments)

    

    