from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class OpenAISettings(BaseSettings):
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: SecretStr

    openai_timeout: float = Field(
        default=30.0,
        gt=0,
    )

    openai_max_retries: int = Field(
        default=2,
        ge=0,
    )
