from fastapi import Request, status
from fastapi.responses import JSONResponse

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
