from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.mcp.client.MCPExternalServer import MCPExternalServer
from app.mcp.client.MCPServerConfig import MCPServerConfig

MCPSERVERS: dict[str, MCPExternalServer] = {
    "github": MCPExternalServer(
        name="github",
        description=(
            "Access GitHub repositories, files, commits, "
            "issues and pull requests."
        ),
        url="https://api.githubcopilot.com/mcp/",
        requires_auth=True
    ),
    "ara": MCPExternalServer(
        name="ara",
        description="Provides calculator tools through the ARA MCP server.",
        url="http://127.0.0.1:8000/mcp/",
    ),

}

"""
List configured external MCP servers and resolve them by name.
"""
class MCPServerRegistry:

    """
    Build the available server list from the defaults and configured tokens.
    Skip servers that require a token when none is configured.
    """
    def __init__(self, mcp_server_config: MCPServerConfig) -> None:

        self.servers: dict[str, MCPExternalServer] = {}

        for server_name, server in MCPSERVERS.items():

            token = mcp_server_config.tokens.get(server_name)

            if server.requires_auth and token is None:
                continue

            # Attach the token to this registry's copy of the server definition.
            self.servers[server_name] = server.model_copy(
                update={"token": token}
            )

    """
    Return the configured server definitions for tool discovery.
    """
    def get_mcp_registry_servers(self) -> list[MCPExternalServer]:

        return list(self.servers.values())


    """
    Return the definition for one server. Reject blank or unknown names.
    """
    def get_servers(self, server_name:str) -> MCPExternalServer:

        server_name = server_name.strip().lower()

        if not server_name or not server_name.strip():
            raise ToolExecutionError("The configured server name cannot be blank")

        if server_name not in self.servers:
            raise ToolExecutionError(f"No capabilities registered for server '{server_name}'")

        return self.servers[server_name]
