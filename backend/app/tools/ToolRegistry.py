from typing import Any

from openai.types.responses import FunctionToolParam

from app.exceptions.custom_exceptions.ToolsExceptions import (
    ToolAlreadyRegisteredError,
    ToolNotFoundError,
)
from app.mcp.client.MCPClient import MCPClient
from app.tools.base.BaseTool import BaseTool
from app.tools.implementations.mcp_discovery.MCPDiscoveryMetadata import MCPDiscoveryMetadata
from app.tools.implementations.mcp_tool.MCPTool import MCPTool

# Registered tools can use any parameter model.
type RegisteredTool = BaseTool[Any]


"""
Keep the tool instances available for execution and provide their function
definitions for model requests.
"""
class ToolRegistry:
    """
    Initialize the registry with no tools. The application registers tools
    during startup.
    """
    def __init__(self) -> None:
        self.tools: dict[str, RegisteredTool] = {}

    """
    Register a tool under its declared name. Validate its definition before
    registration and raise ToolAlreadyRegisteredError for duplicate names.
    """
    def register_tool(self, tool: RegisteredTool) -> None:
        name = tool.name

        if name in self.tools:
            raise ToolAlreadyRegisteredError(f"Tool '{name}' is already registered")

        tool.get_definition()

        self.tools[name] = tool

    """
    Return the tool registered under the requested name. Raise ToolNotFoundError
    when the registry has no matching tool.
    """
    def get_tool(self, name: str) -> RegisteredTool:
        if name not in self.tools:
            raise ToolNotFoundError(f"Tool '{name}' is not registered")

        return self.tools[name]

    """
    Return the OpenAI function tool definitions in registration order.
    """
    def get_definitions(self) -> list[FunctionToolParam]:
        return [tool.get_definition() for tool in self.tools.values()]

    """
    Copy the registry entries so a run can add tools without changing the shared registry.
    The existing tool instances are reused.
    """
    def copy(self) -> "ToolRegistry":

        registry = ToolRegistry()
        registry.tools = self.tools.copy()

        return registry

    """
    Wrap discovered MCP tools with the supplied client and register them under
    server-prefixed names. Skip tools whose local names are already registered.
    """
    def register_external_tools(self, metadata: MCPDiscoveryMetadata, mcp_client: MCPClient) -> None:

        for tool in metadata.tools:

            mcp_tool = MCPTool(
                server_name=metadata.server_name,
                tool=tool,
                mcp_client=mcp_client,
            )

            if mcp_tool.name in self.tools:
                continue

            self.register_tool(mcp_tool)
