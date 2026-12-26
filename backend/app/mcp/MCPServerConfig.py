from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

"""
Read MCP server settings from the environment and local .env file.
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