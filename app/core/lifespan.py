import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from openai import AsyncOpenAI

from app.client import OpenAIClient
from app.config import ModelConfig, OpenAISettings
from config.registry import ModelCapabilitiesRegistry


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:

    logger.info("Initializing application resources")
    openai_settings = OpenAISettings()
    model_config = ModelConfig()

    registry = ModelCapabilitiesRegistry()
    registry.validate_model_config(model_config)

    async with AsyncOpenAI(
        api_key=openai_settings.openai_api_key.get_secret_value(),
        timeout=openai_settings.openai_timeout,
        max_retries=openai_settings.openai_max_retries,
    ) as client:

        app.state.llm_client = OpenAIClient(client)
        app.state.model_config = model_config

        logger.info(
            "OpenAI client initialized with model %s",
            model_config.model,
        )

        yield

        logger.info("Shutting down application resources")