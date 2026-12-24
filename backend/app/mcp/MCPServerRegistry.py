from app.mcp.MCPExternalServer import MCPExternalServer

MCPSERVERS: dict[str, MCPExternalServer] = {
    "github": MCPExternalServer(
        name="github",
        description=(
            "Access GitHub repositories, files, commits, "
            "issues and pull requests."
        ),
        url="https://api.githubcopilot.com/mcp/"
    )

}

"""
List configured external MCP servers and resolve them by name.
"""
class MCPServerRegistry:

    """
    Return the configured server definitions for tool discovery.
    """
    def get_mcp_registry_servers(self) -> list[MCPExternalServer]:

        return list(MCPSERVERS.values())


    """
    Return the definition for one server. Reject blank or unknown names.
    """
    def get_servers(self, server_name:str) -> MCPExternalServer:

        if not server_name or not server_name.strip():
            raise ValueError("The configured server name cannot be blank")

        if server_name not in MCPSERVERS:
            raise ValueError(f"No capabilities registered for server '{server_name}'")

        return MCPSERVERS[server_name]
