from pydantic_settings import BaseSettings, SettingsConfigDict

"""
Read MCP server settings from the environment and local .env file.
"""
class MCPServerConfig(BaseSettings):

    model_config = SettingsConfigDict(
            env_file=".env",
            env_file_encoding="utf-8",
            extra="ignore",
        )