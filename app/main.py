import logging

from fastapi import FastAPI

from app.core.config import settings
from app.core.logging import configure_logging
from app.core.lifespan import lifespan
from app.api.AgentRouter import router as agent_router

configure_logging()

logger = logging.getLogger(__name__)

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

app.include_router(agent_router)

logger.info("Application initialized")