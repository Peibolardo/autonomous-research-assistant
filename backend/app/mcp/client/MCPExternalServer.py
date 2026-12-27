from pydantic import BaseModel, SecretStr

"""
Describe a server's registry name, purpose, endpoint URL, and authentication settings.
"""
class MCPExternalServer(BaseModel):

    name: str
    description: str
    url: str

    enabled: bool = True
    requires_auth: bool = False
    encrypted_token: SecretStr | None = None

    """
    Allow connections when enabled and any required credential is present.
    """
    @property
    def is_available(self) -> bool:
        return self.enabled and (not self.requires_auth or self.encrypted_token is not None)