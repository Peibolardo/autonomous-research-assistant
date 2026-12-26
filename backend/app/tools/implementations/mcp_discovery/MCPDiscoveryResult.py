from pydantic import BaseModel

"""
Summarize MCP discovery in the text returned to the model.
"""
class MCPDiscoveredResult(BaseModel):
    success: bool
    server_name: str
    tools_discovered: int
    message: str
