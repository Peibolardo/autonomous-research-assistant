from openai.types.responses import ResponseInputParam
from pydantic import BaseModel, Field

from app.config.ModelConfig import ModelConfig

"""
LLMRequest is a Pydantic model that represents a request to the LLM (Language Model). It
contains two fields:
- config: An instance of ModelConfig that holds the configuration settings for the LLM request.
- input: The input parameters for the LLM request.
"""
class LLMRequest(BaseModel):

    config: ModelConfig

    # Input items accepted by the OpenAI API may include text, images, or other
    # supported data types.
    input: ResponseInputParam

    tools: list[FunctionToolParam] = Field(
        default_factory=list
    )
