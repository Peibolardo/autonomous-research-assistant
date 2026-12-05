from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

"""
Literal type for reasoning effort levels supported by the model.
Limits the reasoning effort to one of the predefined levels: "none", "low", "medium", "high",
"xhigh", or "max".
"""
type ReasoningEffort = Literal["none", "low", "medium", "high", "xhigh", "max"]


"""
Configure a model invocation. Settings are loaded from the environment or .env.

- model (OPENAI_MODEL): Model identifier sent to the provider. Defaults to gpt-6-luna.
- system_prompt (SYSTEM_PROMPT): Instructions sent on each invocation. Defaults to
  "You are a research assistant."
- max_output_tokens (MAX_OUTPUT_TOKENS): Positive output-token budget per invocation.
  Defaults to 20,000. The model capabilities registry checks the configured limit.
- reasoning_effort (REASONING_EFFORT): Requested reasoning effort. Defaults to medium.
  Supported levels depend on the selected model.
"""
class ModelConfig(BaseSettings):

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    model: str = Field(
        default="gpt-6-luna", validation_alias="OPENAI_MODEL"
    )
    system_prompt: str = Field(
        default="You are a research assistant.", validation_alias="SYSTEM_PROMPT"
    )
    max_output_tokens: int = Field(
        default=20000, validation_alias="MAX_OUTPUT_TOKENS", gt=0
    )
    reasoning_effort: ReasoningEffort = Field(
        default="medium", validation_alias="REASONING_EFFORT"
    )
