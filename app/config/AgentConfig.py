from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentConfig(BaseSettings):

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    max_iterations: int = Field(
        default=10, validation_alias="MAX_AGENT_ITERATIONS", gt=0
    )
    max_tool_calls: int = Field(
        default=20, validation_alias="MAX_TOOL_CALLS", gt=0
    )
    max_total_tokens: int = Field(
        default=100_000, validation_alias="MAX_AGENT_TOKENS", gt=0
    )
    timeout_seconds: float = Field(
        default=120,validation_alias="AGENT_TIMEOUT", gt=0
    )