from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult, Tool

from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.mcp.client.MCPExternalServer import MCPExternalServer
from app.mcp.client.MCPServerRegistry import MCPServerRegistry

"""
Discover and call tools on external MCP servers configured in the registry.
"""
class MCPClient:

    """
    Keep the registry used to resolve server names.
    """
    def __init__(self, mcp_registry: MCPServerRegistry) -> None:

        # Resolve outbound endpoints and tokens through the registry.
        self.mcp_registry = mcp_registry

    """
    Resolve the server by name and collect its tools across all response pages.
    """
    async def list_tools(self, server_name: str,) -> list[Tool]:

        server = self.mcp_registry.get_servers(server_name)

        # Collect every page before passing the tool definitions to the agent.
        tools: list[Tool] = []
        try: 
            async with self._connect(server) as client:
                cursor: str | None = None

                while True:

                    result = await client.list_tools(cursor=cursor)
                    tools.extend(result.tools)
                    cursor = result.next_cursor

                    if cursor is None:
                        break

            return tools
        
        except (MCPError, httpx2.HTTPError, OSError) as exc:
            raise ToolExecutionError("An error occurred while communicating with the MCP server.") from exc

    """
    Resolve the server by name and call the requested tool with its arguments.
    """
    async def call_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> CallToolResult:

        server = self.mcp_registry.get_servers(server_name)

        try: 
            async with self._connect(server) as client:
                return await client.call_tool(tool_name, arguments)
            
        except (MCPError, httpx2.HTTPError, OSError) as exc:
                    raise ToolExecutionError("An error occurred while communicating with the MCP server.") from exc


    """
    Create an SDK client for a configured server without opening the connection.
    """
    def _create_client(self, server_name: str) -> Client:
        return Client(self.mcp_registry.get_servers(server_name).url)


    """
    Open an HTTP client and MCP session for one discovery or tool call.
    Use the selected server's token when one is configured.
    """
    @asynccontextmanager
    async def _connect(self, server: MCPExternalServer) -> AsyncGenerator[Client]:

        headers: dict[str, str] = {}

        if server.token is not None:
            token = server.token.get_secret_value()
            headers["Authorization"] = f"Bearer {token}"

        try:
            async with httpx2.AsyncClient(headers=headers, timeout=httpx2.Timeout(30.0, read=300.0)) as http_client:

                transport = streamable_http_client(server.url, http_client=http_client)

                async with Client(transport) as client:
                    yield client

        except* (MCPError, httpx2.HTTPError, OSError) as exc:

            raise ToolExecutionError(f"Unable to communicate with MCP server '{server.name}'.") from exc