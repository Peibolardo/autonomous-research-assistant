from pydantic import SecretStr

from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.mcp.client.MCPExternalServer import MCPExternalServer
from app.models.MCPServerSettings import MCPServerSettings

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
    Combine built-in server definitions with persisted enabled flags and encrypted tokens.
    """
    def __init__(self, server_settings: list[MCPServerSettings]) -> None:

        self.servers: dict[str, MCPExternalServer] = {}

        # Get all the server registered settings
        settings_registry = {
            settings.server_name: settings
            for settings in server_settings
        }

        for server_name, server in MCPSERVERS.items():

            # Get the settings for the specific external server
            settings = settings_registry.get(server_name)

            encrypted_token = (
                SecretStr(settings.encrypted_token)
                if settings is not None
                and settings.encrypted_token is not None
                else None
            )

            enabled = (
                settings.enabled
                if settings is not None
                else not server.requires_auth
            )

            self.servers[server_name] = server.model_copy(
                update={
                    "enabled": enabled,
                    "encrypted_token": encrypted_token,
                }
            )

    
    """
    List servers the agent can discover and call.
    """
    def get_mcp_registry_servers(self) -> list[MCPExternalServer]:

        return [
            server
            for server in self.servers.values()
            if server.is_available
        ]


    """
    Resolve an available server by name. Reject blank, unknown, and unavailable servers.
    """
    def get_servers(self, server_name:str) -> MCPExternalServer:

        server_name = server_name.strip().lower()

        if not server_name or not server_name.strip():
            raise ToolExecutionError("The configured server name cannot be blank")

        if server_name not in self.servers:
            raise ToolExecutionError(f"No capabilities registered for server '{server_name}'")

        server = self.servers.get(server_name)

        if server is None:
            raise ToolExecutionError(
                f"No capabilities registered for server '{server_name}'."
            )

        if not server.is_available:
            raise ToolExecutionError(f"MCP server '{server_name}' is unavailable.")

        return server

    """
    List every configured server, including unavailable servers.
    """
    def get_all_servers(self) -> list[MCPExternalServer]:

        return list(self.servers.values())

    def update_server(self, settings: MCPServerSettings) -> None:

        server = self.servers.get(settings.server_name)

        if server is None:
            raise ToolExecutionError(
                f"Unknown MCP server '{settings.server_name}'."
            )

        encrypted_token = (
            SecretStr(settings.encrypted_token)
            if settings.encrypted_token is not None
            else None
        )

        self.servers[settings.server_name] = server.model_copy(
            update={
                "enabled": settings.enabled,
                "encrypted_token": encrypted_token,
            }
        )