from openai.types.responses import FunctionToolParam

from app.mcp.MCPClient import MCPClient
from app.tools.base.BaseTool import BaseTool
from app.tools.implementations.discovery.MCPDiscoveryParameters import MCPDiscoveryParameters

"""
Define the tool metadata and inputs for discovering tools on an external MCP server.
"""
class MCPDiscoveryTool(BaseTool[MCPDiscoveryParameters]):

    name = "discover_mcp_tools"

    description = "Discover tools from an external MCP server."

    parameters = MCPDiscoveryParameters


    def __init__(self, mcp_client: MCPClient) -> None:

        self.mcp_client = mcp_client

    """
    Reserve the shared tool execution entry point for the discovery implementation.
    """
    async def execute(self, arguments: MCPDiscoveryParameters) -> str:

        

        raise NotImplementedError

    """
    Include the configured servers in the definition shown to the model.
    Override the method to give the description with the servers available
    """
    def get_definition(self) -> FunctionToolParam:
        definition = super().get_definition()
        definition["description"] = self._fill_description()
        return definition

    """
    List the configured MCP server names and descriptions in the tool definition.
    """
    def _fill_description(self) -> str:

        servers = self.mcp_client.mcp_registry.get_mcp_registry_servers()
        
        description = "Discover tools from an external MCP server. Available servers:"
        for server in servers:
            description += f" {server.name} ({server.description})"

        return description
