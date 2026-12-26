from openai.types.responses import FunctionToolParam

from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.mcp.MCPClient import MCPClient
from app.tools.base.BaseTool import BaseTool
from app.tools.implementations.mcp_discovery.MCPDiscoveryMetadata import MCPDiscoveryMetadata
from app.tools.implementations.mcp_discovery.MCPDiscoveryParameters import MCPDiscoveryParameters
from app.tools.implementations.mcp_discovery.MCPDiscoveryResult import MCPDiscoveredResult
from app.tools.implementations.mcp_discovery.ToolExecutionOutput import ToolExecutionOutput

"""
Define the tool metadata and inputs for discovering tools on an external MCP server.
"""
class MCPDiscoveryTool(BaseTool[MCPDiscoveryParameters]):

    name = "discover_mcp_tools"

    description = "Discover tools from an external MCP server."

    parameters = MCPDiscoveryParameters


    """
    Keep the MCP client used to look up tools on the requested server.
    """
    def __init__(self, mcp_client: MCPClient) -> None:

        self.mcp_client = mcp_client


    """
    Fetch the server's tools. Return the discovery summary as JSON and keep
    the complete tool definitions in internal metadata.
    """
    async def execute(self, arguments: MCPDiscoveryParameters) -> ToolExecutionOutput:

        try:
            server_tools = await self.mcp_client.list_tools(arguments.server_name)

            result = MCPDiscoveredResult(
                success=True,
                server_name=arguments.server_name,
                tools_discovered=len(server_tools),
                message=(
                    f"Successfully discovered {len(server_tools)} tools "
                    f"from the '{arguments.server_name}' MCP server."
                )
            )

            return ToolExecutionOutput(
                output=result.model_dump_json(),
                metadata=MCPDiscoveryMetadata(
                    server_name=arguments.server_name,
                    tools=server_tools,
                ),
            )

        except OSError as exc:
            raise ToolExecutionError("Unable to discover tools from the MCP server.") from exc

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
