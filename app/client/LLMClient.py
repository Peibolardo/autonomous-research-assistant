from typing import Protocol

from app.models.LLMRequest import LLMRequest
from app.models.LLMResponse import LLMResponse

'''
Protocol class to define the interface for an LLM client. 
Any class that implements this protocol must provide an asynchronous generate method that takes an LLMRequest and returns an LLMResponse.
'''
class LLMClient(Protocol):

    async def generate(
        self,
        request: LLMRequest,
    ) -> LLMResponse:
        ...