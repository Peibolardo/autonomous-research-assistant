from pydantic import BaseModel, SecretStr

"""
Describe an external MCP server by its registry name, purpose, and endpoint URL.
"""
class MCPExternalServer(BaseModel):

    name: str
    description: str
    url: str
    requires_auth: bool = False
    token: SecretStr | None = None