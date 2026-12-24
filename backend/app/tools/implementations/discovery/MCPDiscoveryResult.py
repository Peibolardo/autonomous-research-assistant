from pydantic import BaseModel


class MCPDiscoveredResult(BaseModel):
    success: bool
    server_name: str
    tools_discovered: int
    message: str
