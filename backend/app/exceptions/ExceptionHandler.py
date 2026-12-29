from fastapi import Request, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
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
from app.exceptions.custom_exceptions.MCPExceptions import MCPManagementError
from app.exceptions.custom_exceptions.PersistenceExceptions import (
    ArtifactFileNotFoundError,
    ArtifactNotFoundError,
    ExecutionNotFoundError,
    ExecutionStateError,
    PersistenceError,
    SessionNotFoundError,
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



    """
    Return safe persistence errors using the existing JSON error response.
    """
    @staticmethod
    async def handle_persistence_exception(request: Request, exc: PersistenceError) -> JSONResponse:
        if isinstance(exc, (
            SessionNotFoundError, ExecutionNotFoundError, ArtifactNotFoundError,
            ArtifactFileNotFoundError,
        )):
            status_code = status.HTTP_404_NOT_FOUND
        elif isinstance(exc, ExecutionStateError):
            status_code = status.HTTP_409_CONFLICT
        else:
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={"error": "Persistence operation failed."},
            )

        return JSONResponse(status_code=status_code, content={"error": str(exc)})

    """
    Return a safe MCP management error using the existing API error format.
    """
    @staticmethod
    async def handle_mcp_management_exception(
        request: Request, exc: MCPManagementError,
    ) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": str(exc)})

    """
    Keep submitted credentials out of validation responses for the MCP management API.
    """
    @staticmethod
    async def handle_request_validation_exception(
        request: Request, exc: RequestValidationError,
    ) -> JSONResponse:
        path = request.url.path.removeprefix(request.scope.get("root_path", ""))
        if path.startswith("/mcp-servers/"):
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                content={"error": "Invalid MCP configuration request."},
            )
        return await request_validation_exception_handler(request, exc)
