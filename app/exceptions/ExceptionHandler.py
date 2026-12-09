from fastapi import Request, status
from fastapi.responses import JSONResponse

from app.exceptions.custom_exceptions.AgentExceptions import (
    AgentError,
    AgentExecutionError,
    AgentIterationLimitError,
    AgentTimeoutError,
    AgentTokenLimitError,
    AgentToolCallLimitError,
)
from app.exceptions.custom_exceptions.LLMExceptions import (
    LLMConnectionError,
    LLMError,
    LLMProviderError,
    LLMRateLimitError,
)


class ExceptionHandler:
    """
    Use the same JSON error format as the PKB AI service.
    """
    @staticmethod
    async def handle_llm_exception(request: Request, exc: LLMError) -> JSONResponse:
        if isinstance(exc, LLMRateLimitError):
            status_code = status.HTTP_429_TOO_MANY_REQUESTS
        elif isinstance(exc, LLMConnectionError):
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        elif isinstance(exc, LLMProviderError):
            status_code = status.HTTP_502_BAD_GATEWAY
        else:
            status_code = status.HTTP_500_INTERNAL_SERVER_ERROR

        return JSONResponse(status_code=status_code, content={"error": str(exc)})

    """
    Return agent failures in the same JSON format as LLM errors.
    """
    @staticmethod
    async def handle_agent_exception(request: Request, exc: AgentError) -> JSONResponse:
        if isinstance(
            exc, (AgentIterationLimitError, AgentToolCallLimitError, AgentTokenLimitError)
        ):
            status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        elif isinstance(exc, AgentTimeoutError):
            status_code = status.HTTP_504_GATEWAY_TIMEOUT
        elif isinstance(exc, AgentExecutionError):
            status_code = status.HTTP_502_BAD_GATEWAY
        else:
            status_code = status.HTTP_500_INTERNAL_SERVER_ERROR

        return JSONResponse(status_code=status_code, content={"error": str(exc)})
