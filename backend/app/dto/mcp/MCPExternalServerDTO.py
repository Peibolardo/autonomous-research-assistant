from pydantic import BaseModel

"""
Expose external server status and indicate whether credentials are configured.
"""
class MCPServerDTO(BaseModel):

    name: str
    description: str
    url: str

    enabled: bool
    requires_auth: bool
    has_credentials: bool
    available: bool
