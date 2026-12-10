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
    input_tokens: int = Field(default=0,ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    reasoning_tokens: int = Field(default=0, ge=0)

    # Record the input tokens served by prompt caching.
    cached_tokens: int = Field(default=0, ge=0)

    """
    Add one model response's usage to the running totals in place.
    """
    def accumulate(self, usage: "TokenUsage") -> None:

        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        self.total_tokens += usage.total_tokens
        self.reasoning_tokens += usage.reasoning_tokens
        self.cached_tokens += usage.cached_tokens
