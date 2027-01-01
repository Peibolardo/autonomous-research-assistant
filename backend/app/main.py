import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.lifespan import lifespan
from app.core.logging import configure_logging
from app.exceptions.custom_exceptions.AgentExceptions import AgentError
from app.exceptions.custom_exceptions.LLMExceptions import LLMError
from app.exceptions.custom_exceptions.MCPExceptions import MCPManagementError
from app.exceptions.custom_exceptions.PersistenceExceptions import PersistenceError
from app.exceptions.ExceptionHandler import ExceptionHandler
from app.router.AgentRouter import router as agent_router
from app.router.ArtifactRouter import router as artifact_router
from app.router.ExecutionRouter import router as execution_router
from app.router.MCPManagementRouter import router as mcp_management_router
from app.router.SessionRouter import router as session_router

configure_logging()

logger = logging.getLogger(__name__)

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

app.include_router(agent_router)
app.include_router(session_router)
app.include_router(execution_router)
app.include_router(artifact_router)
app.include_router(mcp_management_router)


# Register the exception handler for LLMError to handle exceptions raised by the LLM client.
@app.exception_handler(LLMError)
async def handle_llm_exception(request: Request, exc: LLMError) -> JSONResponse:
    return await ExceptionHandler.handle_llm_exception(request, exc)


# Register the exception handler for failures in the agent loop.
@app.exception_handler(AgentError)
async def handle_agent_exception(request: Request, exc: AgentError) -> JSONResponse:
    return await ExceptionHandler.handle_agent_exception(request, exc)


# Register the error handler for session and execution persistence operations.
@app.exception_handler(PersistenceError)
async def handle_persistence_exception(request: Request, exc: PersistenceError) -> JSONResponse:
    return await ExceptionHandler.handle_persistence_exception(request, exc)


# Keep management errors and credential validation responses free of provider details.
@app.exception_handler(MCPManagementError)
async def handle_mcp_management_exception(request: Request, exc: MCPManagementError) -> JSONResponse:
    return await ExceptionHandler.handle_mcp_management_exception(request, exc)


@app.exception_handler(RequestValidationError)
async def handle_request_validation_exception(request: Request, exc: RequestValidationError) -> JSONResponse:
    return await ExceptionHandler.handle_request_validation_exception(request, exc)


logger.info("Application initialized")

"""
Endpoint to check the application is up
User for docker deployment
"""
@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
