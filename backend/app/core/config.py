from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    
    app_name: str = "Autonomous Research Assistant"
    app_version: str = "0.1.0"
    log_level: str = "INFO"
    database_url: str | None = Field(default=None, validation_alias="DATABASE_URL")

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    mcp_encryption_key: SecretStr | None = Field(
        default=None,
        validation_alias="MCP_ENCRYPTION_KEY",
    )


settings = Settings()
