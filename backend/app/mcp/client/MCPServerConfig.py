from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

"""
Load MCP tokens by server name from the environment or local .env file.
For example, MCP_TOKENS__GITHUB configures the GitHub token.
"""
class MCPServerConfig(BaseSettings):

    tokens: dict[str, SecretStr] = Field(default_factory=dict)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="MCP_",
        env_nested_delimiter="__",
        env_ignore_empty=True,
        extra="ignore",
    )