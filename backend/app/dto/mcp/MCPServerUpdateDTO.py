from pydantic import BaseModel, ConfigDict, SecretStr, StrictBool, field_validator

"""
Accept only the enabled state of an existing integration.
"""
class MCPServerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


"""
Accept a bearer token without including its value in the model representation.
"""
class MCPCredentialUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr

    """
    Reject empty tokens, whitespace, and invalid HTTP header characters.
    """
    @field_validator("token")
    @classmethod
    def validate_token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value()
        if not token or len(token) > 4096 or any(not 33 <= ord(char) <= 126 for char in token):
            raise ValueError("Provide a non-empty bearer token without whitespace.")
        return value
