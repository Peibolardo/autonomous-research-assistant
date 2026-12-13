import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from openai import AsyncOpenAI
from tavily import AsyncTavilyClient

from app.client.OpenAIClient import OpenAIClient
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.config.OpenAISettings import OpenAISettings
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.config.TavilySettings import TavilySettings
from app.core.config import Settings
from app.database.Database import Database
from app.tools.implementations.calculator.CalculatorTool import CalculatorTool
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)
from app.tools.implementations.web_fetch.WebFetchTool import WebFetchTool
from app.tools.implementations.web_search.WebSearchTool import WebSearchTool
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry

logger = logging.getLogger(__name__)


"""
Initialize the PostgreSQL connection pool and both shared SDK clients at startup.

Verify the database connection before opening the SDK clients. Use OpenAIClient
for LLM requests and share AsyncTavilyClient between web search and web fetch.

Publish the database, LLM client, configurations, registry, and executor through
app.state.

Release the database pool and SDK clients when the lifespan exits.
"""
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("Initializing application resources")

    # Load provider keys from the environment or .env.
    openai_settings = OpenAISettings()  # type: ignore[call-arg]
    tavily_settings = TavilySettings()  # type: ignore[call-arg]
    model_config = ModelConfig()
    agent_config = AgentConfig()
    settings = Settings()

    capabilities_registry = ModelCapabilitiesRegistry()
    capabilities_registry.validate_model_config(model_config)
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL must be configured before starting the application.")

    database = Database(settings.database_url)

    try:

        await database.check_connection()
        logger.info("PostgreSQL connection established")

        async with (
            AsyncOpenAI(
                api_key=openai_settings.openai_api_key.get_secret_value(),
                timeout=openai_settings.openai_timeout,
                max_retries=openai_settings.openai_max_retries,
            ) as client,
            AsyncTavilyClient(
                api_key=tavily_settings.tavily_api_key.get_secret_value(),
            ) as tavily_client,
        ):
            tool_registry = ToolRegistry()
            await register_tools(tool_registry, tavily_client)

            app.state.llm_client = OpenAIClient(client)
            app.state.model_config = model_config
            app.state.agent_config = agent_config
            app.state.tool_registry = tool_registry
            app.state.tool_executor = ToolExecutor(tool_registry)
            app.state.database = database

            logger.info("OpenAI client initialized with model %s", model_config.model)
            logger.info("Connection established with %s", model_config.model)


            yield

    finally:

        await database.close()
        logger.info("Application resources released")


"""
Register the built-in tools at startup. Inject the shared Tavily client
into web search and web fetch so both reuse its connection pool. Document
generation writes the supplied report to local storage.
"""
async def register_tools(registry: ToolRegistry, tavily_client: AsyncTavilyClient) -> None:
    registry.register_tool(CalculatorTool())
    registry.register_tool(WebSearchTool(tavily_client))
    registry.register_tool(WebFetchTool(tavily_client))
    registry.register_tool(DocumentGeneratorTool())
