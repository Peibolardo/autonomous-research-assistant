from pydantic import BaseModel, Field

"""
TokenUsage represents token usage for an LLM request.
- input_tokens: The number of input tokens.
- output_tokens: The number of output tokens.
- total_tokens: The total number of tokens in the request.
- reasoning_tokens: The number of tokens used for reasoning.
- cached_tokens: The number of input tokens served by prompt caching.
"""
class TokenUsage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    reasoning_tokens: int = Field(default=0, ge=0)

    # Record the input tokens served by prompt caching.
    cached_tokens: int = Field(default=0, ge=0)
