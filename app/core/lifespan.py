import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from openai import AsyncOpenAI

from app.client.OpenAIClient import OpenAIClient
from app.config.ModelConfig import ModelConfig
from app.config.OpenAISettings import OpenAISettings
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry
from app.tools.implementations.calculator import CalculatorTool

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("Initializing application resources")
    # BaseSettings loads the required API key from the environment or .env.
    openai_settings = OpenAISettings()  # type: ignore[call-arg]
    model_config = ModelConfig()

    registry = ModelCapabilitiesRegistry()
    registry.validate_model_config(model_config)

    # Initialize the tool registry and register tools.
    tool_registry = ToolRegistry()
    await register_tools(tool_registry)

    async with AsyncOpenAI(
        api_key=openai_settings.openai_api_key.get_secret_value(),
        timeout=openai_settings.openai_timeout,
        max_retries=openai_settings.openai_max_retries,
    ) as client:
        app.state.llm_client = OpenAIClient(client)
        app.state.model_config = model_config
        app.state.tool_registry = tool_registry
        app.state.tool_executor = ToolExecutor(tool_registry)

        logger.info("OpenAI client initialized with model %s", model_config.model)
        yield
        logger.info("Shutting down application resources")


"""
Register application tools at startup.
"""
async def register_tools(registry: ToolRegistry) -> None:

    registry.register_tool(CalculatorTool())

    pass
