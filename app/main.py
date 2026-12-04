import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.AgentRouter import router as agent_router
from app.core.config import settings
from app.core.lifespan import lifespan
from app.core.logging import configure_logging
from app.exceptions.ExceptionHandler import ExceptionHandler
from app.exceptions.custom_exceptions.LLMExceptions import LLMError

configure_logging()

logger = logging.getLogger(__name__)

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

app.include_router(agent_router)


# Register the exception handler for LLMError to handle exceptions raised by the LLM client.
@app.exception_handler(LLMError)
async def handle_llm_exception(request: Request, exc: LLMError) -> JSONResponse:
    return await ExceptionHandler.handle_llm_exception(request, exc)


logger.info("Application initialized")
