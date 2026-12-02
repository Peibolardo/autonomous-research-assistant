from typing import Literal

from pydantic_settings import SettingsConfigDict, BaseSettings
from pydantic import Field


'''
Literal type for reasoning effort levels supported by the model. 
Limits the reasoning effort to one of the predefined levels: "none", "low", "medium", "high", "xhigh", or "max".
'''
type ReasoningEffort = Literal[
    "none", "low", "medium", "high", "xhigh", "max"
]

'''
Configuration for the model used. This includes the model name, system prompt, maximum output tokens, and reasoning effort level.
'''
class ModelConfig(BaseSettings):

    model_config = SettingsConfigDict(
            env_file=".env",
            env_file_encoding="utf-8",
            extra="ignore"
        )

    model: str = Field(
        default="gpt-6-luna",
        validation_alias="OPENAI_MODEL"
    )
    
    system_prompt: str = Field(
        default="You are a research assistant.",
        validation_alias="SYSTEM_PROMPT"
    )
    max_output_tokens: int = Field(
        default=1024,
        validation_alias="MAX_OUTPUT_TOKENS",
        gt=0
    )
    reasoning_effort: ReasoningEffort = Field(
        default="medium",
        validation_alias="REASONING_EFFORT"
    )

    