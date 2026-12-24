from pydantic import BaseModel

"""
Describe an external MCP server by its registry name, purpose, and endpoint URL.
"""
class MCPExternalServer(BaseModel):

    name: str
    description: str
    url: str