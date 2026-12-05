from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

"""
Load the Tavily API key from the environment or the shared .env file.
"""
class TavilySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    tavily_api_key: SecretStr
