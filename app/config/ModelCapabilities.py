from pydantic import BaseModel, ConfigDict, Field

'''
Capabilities of the model used.
This includes the context window size, maximum output tokens, support for tool calling, support for structured output, and supported reasoning effort levels.
'''
class ModelCapabilities(BaseModel):

    model_config = ConfigDict(frozen=True)

    context_window: int = Field(gt=0)
    max_output_tokens: int = Field(gt=0)
    supports_tool_calling: bool 
    supports_structured_output: bool 
    supported_reasoning_efforts: tuple[str, ...]