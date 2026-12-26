from app.tools.base.ToolParameters import ToolParameters

"""
Identify the configured MCP server whose tools should be discovered.
"""
class MCPDiscoveryParameters(ToolParameters):
    server_name: str