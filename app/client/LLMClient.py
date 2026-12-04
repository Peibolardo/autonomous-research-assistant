from typing import Protocol

from app.models.LLMRequest import LLMRequest
from app.models.LLMResponse import LLMResponse

'''
Protocol that defines the asynchronous interface shared by LLM clients.
A class satisfies the protocol by providing the matching generate method.
'''
class LLMClient(Protocol):

    '''
    Function that invokes the model once with the input and configuration in LLMRequest.

    The caller supplies the input for each invocation, including any prior context.
    LLMResponse carries the generated text, original output items, and response status. 
    Token usage and the incomplete reason may be absent.
    The orchestration layer manages history, tool execution, and follow-up calls.
    '''
    async def generate(
        self,
        request: LLMRequest,
    ) -> LLMResponse:
        ...
