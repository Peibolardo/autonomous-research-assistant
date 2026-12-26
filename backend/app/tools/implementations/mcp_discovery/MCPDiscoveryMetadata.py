from mcp.types import Tool
from pydantic import BaseModel

"""
Keep the server name and full tool definitions returned by MCP discovery.
"""
class MCPDiscoveryMetadata(BaseModel):

    server_name: str
    tools: list[Tool]