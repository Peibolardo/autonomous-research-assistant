from typing import Any

from mcp.server import Server

"""
Create the MCP Server and start the configuration
"""
def create_mcp_server() -> Server[Any]:
    return Server(
        name="autonomous-research-assistant",
        version="0.1.0",
    )