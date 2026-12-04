from openai.types.responses import ResponseInputParam
from pydantic import BaseModel

from app.config.ModelConfig import ModelConfig

'''
LLMRequest is a Pydantic model that represents a request to the LLM (Language Model). It contains two fields:
- config: An instance of ModelConfig that holds the configuration settings for the LLM request.
- input: The input parameters for the LLM request.
'''
class LLMRequest(BaseModel):

    config: ModelConfig

    # List of elements admitted by the OpenAI API as input parameters for a response. This can include text, images, or other data types that the model can process.
    input: ResponseInputParam