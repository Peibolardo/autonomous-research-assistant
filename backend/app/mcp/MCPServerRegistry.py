from app.mcp.MCPExternalServer import MCPExternalServer

MCPSERVERS: dict[str, MCPExternalServer] = {
    "github": MCPExternalServer(
        name="github",
        description="",
        url="https://api.githubcopilot.com/mcp/"
    )

}

class MCPServerRegistry:

    def get_mcp_registry_servers(self) -> list[MCPExternalServer]:

        mcp_servers = []
        
        for server in MCPSERVERS.values():
            mcp_servers.append(server)

        return mcp_servers


    def get_server_capabilities(self, server_name:str) -> MCPExternalServer:

        if not server_name or not server_name.strip():
            raise ValueError("The configured server name cannot be blank")

        if server_name not in MCPSERVERS:
            raise ValueError(f"No capabilities registered for server '{server_name}'")

        return MCPSERVERS[server_name]
    
    

