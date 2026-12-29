import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.routing import Mount
from tavily import AsyncTavilyClient

from app.database.Database import Database
from app.mcp.client.MCPClient import MCPClient
from app.mcp.client.MCPServerRegistry import MCPSERVERS, MCPServerRegistry
from app.mcp.server.MCPServer import create_mcp_server
from app.mcp.server.MCPToolHandlers import MCPToolHandlers
from app.repositories.MCPServerSettingsRepository import MCPServerSettingsRepository
from app.tools.implementations.calculator.CalculatorTool import CalculatorTool
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)
from app.tools.implementations.mcp_discovery.MCPDiscoveryTool import MCPDiscoveryTool
from app.tools.implementations.web_fetch.WebFetchTool import WebFetchTool
from app.tools.implementations.web_search.WebSearchTool import WebSearchTool
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry

logger = logging.getLogger(__name__)


"""
Initialize missing predefined server settings and load
the persisted MCP runtime configuration.
"""
async def initialize_mcp_registry(database: Database) -> MCPServerRegistry:

    # Load the configured servers for outbound MCP discovery and calls.
    # Apply persisted settings to the built-in server definitions.
    async with database.session_factory.begin() as db:

        repository = MCPServerSettingsRepository(db)

        await repository.initialize_defaults({
            name: not server.requires_auth
            for name, server in MCPSERVERS.items()
        })

        server_settings = await repository.find_all()

    return MCPServerRegistry(server_settings)

"""
Register the built-in tools at startup. Inject the shared Tavily client into web search and web fetch so both reuse its connection pool.
Document generation writes the supplied report to local storage. The MCP discovery tool uses the shared MCP client to access configured external servers.
"""
def build_tool_registry(tavily_client: AsyncTavilyClient, mcp_client: MCPClient) -> ToolRegistry:

    registry = ToolRegistry()

    registry.register_tool(CalculatorTool())
    registry.register_tool(WebSearchTool(tavily_client))
    registry.register_tool(WebFetchTool(tavily_client))
    registry.register_tool(DocumentGeneratorTool())
    registry.register_tool(MCPDiscoveryTool(mcp_client))

    return registry


"""
Mount the native MCP server and manage its session
manager throughout the application's lifetime.
"""
@asynccontextmanager
async def mount_mcp_server(app: FastAPI, tool_registry: ToolRegistry, tool_executor: ToolExecutor,) -> AsyncGenerator[None, None]:

    # Initialize the MCP server with a fresh session manager at each startup.
    native_registry = tool_registry.copy()

    # Avoid exposing recursive MCP discovery.
    native_registry.tools.pop(MCPDiscoveryTool.name)

    mcp_server = create_mcp_server(MCPToolHandlers(native_registry, tool_executor))
    mcp_app = mcp_server.streamable_http_app(streamable_http_path="/")
    mcp_route = Mount("/mcp", app=mcp_app)

    # Save the MCP server in app.state.
    app.state.mcp_server = mcp_server

    # Keep the /mcp route mounted while its session manager is running.
    async with mcp_server.session_manager.run():
        app.router.routes.append(mcp_route)
        try:
            logger.info("MCP server initialized")
            yield

        finally:
            app.router.routes.remove(mcp_route)

    logger.info("MCP server stopped")