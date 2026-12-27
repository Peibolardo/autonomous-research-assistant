from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult, Tool
from app.core.logging import mcp_credentials_in_use
from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.infraestructure.CredentialEncryptionService import CredentialEncryptionService
from app.mcp.client.MCPExternalServer import MCPExternalServer
from app.mcp.client.MCPServerRegistry import MCPServerRegistry

"""
Discover and call tools on external MCP servers configured in the registry.
"""
class MCPClient:

    """
    Keep the registry and shared service used to decrypt server credentials.
    """
    def __init__(
        self, mcp_registry: MCPServerRegistry,
        credential_encryption_service: CredentialEncryptionService,
    ) -> None:

        # Resolve outbound endpoints and tokens through the registry.
        self.mcp_registry = mcp_registry
        self.credential_encryption_service = credential_encryption_service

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
        
        except (MCPError, httpx2.HTTPError, OSError):
            raise ToolExecutionError("An error occurred while communicating with the MCP server.") from None

    """
    Resolve the server by name and call the requested tool with its arguments.
    """
    async def call_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> CallToolResult:

        server = self.mcp_registry.get_servers(server_name)

        try: 
            async with self._connect(server) as client:
                result = await client.call_tool(tool_name, arguments)

                if result.is_error:
                    return CallToolResult(
                        content=[],
                        is_error=True,
                    )

            return result
            
        except (MCPError, httpx2.HTTPError, OSError):
            raise ToolExecutionError("An error occurred while communicating with the MCP server.") from None


    """
    Open an HTTP client and MCP session for one discovery or tool call.
    Decrypt the selected server's token only when building its HTTP headers.
    """
    @asynccontextmanager
    async def _connect(self, server: MCPExternalServer,) -> AsyncGenerator[Client]:

        headers: dict[str, str] = {}

        if server.encrypted_token is not None:

            token = self.credential_encryption_service.decrypt(server.encrypted_token.get_secret_value())

            headers["Authorization"] = (f"Bearer {token.get_secret_value()}")

            if not token:
                raise ToolExecutionError(
                    "The stored MCP credential is empty."
                )

            headers["Authorization"] = f"Bearer {token}"

        log_scope = mcp_credentials_in_use.set(
            server.encrypted_token is not None
        )

        try:
            async with httpx2.AsyncClient(
                headers=headers,
                timeout=httpx2.Timeout(30.0, read=300.0),
            ) as http_client:

                transport = streamable_http_client(
                    server.url,
                    http_client=http_client,
                )

                async with Client(transport) as client:
                    yield client

        except* (MCPError, httpx2.HTTPError, OSError):
            raise ToolExecutionError(
                f"Unable to communicate with MCP server '{server.name}'."
            ) from None

        finally:
            mcp_credentials_in_use.reset(log_scope)