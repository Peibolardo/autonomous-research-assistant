from pydantic import BaseModel, Field

'''
TokenUsage is a Pydantic model that represents the usage of tokens in a request to the LLM (Language Model). It contains four fields:
- input_tokens: The number of tokens used in the input of the request.
- output_tokens: The number of tokens used in the output of the request.
- total_tokens: The total number of tokens used in the request.
- reasoning_tokens: The number of tokens used for reasoning in the request.
- cached_tokens: The number of tokens that were cached and not counted towards the total usage.
'''
class TokenUsage(BaseModel):

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    reasoning_tokens: int = Field(default=0, ge=0)

    # For prompt caching, the number of tokens that were cached and not counted towards the total usage. This field is used in the future
    cached_tokens: int = Field(default=0, ge=0)