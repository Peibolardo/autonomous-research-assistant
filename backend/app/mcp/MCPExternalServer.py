from pydantic import BaseModel, SecretStr

"""
Describe a server's registry name, purpose, endpoint URL, and authentication settings.
"""
class MCPExternalServer(BaseModel):

    name: str
    description: str
    url: str
    requires_auth: bool = False
    token: SecretStr | None = None