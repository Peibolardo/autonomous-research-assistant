from pydantic import Field, SecretStr

openai_api_key: SecretStr

openai_timeout: float = Field(
    default=30.0,
    gt=0,
)

openai_max_retries: int = Field(
    default=2,
    ge=0,
)