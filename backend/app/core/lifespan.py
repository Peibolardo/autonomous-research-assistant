import asyncio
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
from app.core.lifespan_helper import (
    build_tool_registry,
    initialize_mcp_registry,
    mount_mcp_server,
)
from app.database.Database import Database
from app.infraestructure.CredentialEncryptionService import CredentialEncryptionService
from app.infraestructure.SessionOperationManager import SessionOperationManager
from app.infraestructure.SummaryService import SummaryService
from app.infraestructure.TokenEstimator import TokenEstimator
from app.mcp.client.MCPClient import MCPClient
from app.services.ArtifactService import ArtifactService
from app.services.SessionService import SessionService
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)
from app.tools.ToolExecutor import ToolExecutor

logger = logging.getLogger(__name__)


"""
Initialize PostgreSQL, the OpenAI and Tavily clients, and the MCP integration at startup.

Verify the database connection before opening the SDK clients. Use OpenAIClient
for LLM requests and share AsyncTavilyClient between web search and web fetch.

Load persisted MCP settings, the registry, and the shared credential service
for outbound MCP calls. Start the ARA MCP server
on /mcp for inbound calls using the shared tool registry and executor.

Use the configured model tokenizer to cap output from the shared executor.
Share one session operation manager between research, memory, and session mutations.

Publish the database, LLM client, configurations, registry, executor, and shared
session memory service through app.state.

Cancel pending session memory work before releasing the SDK clients and database pool.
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

    operation_manager = SessionOperationManager()

    if settings.mcp_encryption_key is None:
        raise RuntimeError(
            "MCP_ENCRYPTION_KEY must be configured."
        )

    credential_encryption_service = CredentialEncryptionService(settings.mcp_encryption_key)

    if not settings.database_url:
        raise RuntimeError("DATABASE_URL must be configured before starting the application.")

    database = Database(settings.database_url)

    try:

        await database.check_connection()
        logger.info("PostgreSQL connection established")

        async with (
            AsyncOpenAI(api_key=openai_settings.openai_api_key.get_secret_value(), timeout=openai_settings.openai_timeout, max_retries=openai_settings.openai_max_retries
                        ) as client,
            AsyncTavilyClient(api_key=tavily_settings.tavily_api_key.get_secret_value()
                              ) as tavily_client,
        ):

            # Initialize MCP Server registry and the MCP Client
            mcp_server_registry = await initialize_mcp_registry(database)
            mcp_client = MCPClient(mcp_server_registry, credential_encryption_service)

            # Initialize Tool registry and the executor
            tool_registry = build_tool_registry(tavily_client, mcp_client)
            tool_executor = ToolExecutor(tool_registry, TokenEstimator(model_config.model),)

            llm_client = OpenAIClient(client)
            session_memory_service = SessionService(
                database.session_factory,
                operation_manager=operation_manager,
                summary_service=SummaryService(llm_client, model_config, agent_config),
                artifact_service=ArtifactService(
                    database.session_factory, DocumentGeneratorTool.STORAGE_DIR,
                ),
            )

            app.state.llm_client = llm_client
            app.state.session_memory_service = session_memory_service
            app.state.model_config = model_config
            app.state.agent_config = agent_config
            app.state.tool_registry = tool_registry
            app.state.tool_executor = tool_executor
            app.state.database = database
            app.state.mcp_registry = mcp_server_registry
            app.state.mcp_client = mcp_client
            app.state.credential_encryption_service = credential_encryption_service
            app.state.mcp_update_lock = asyncio.Lock()
            app.state.session_operation_manager = operation_manager

            logger.info("OpenAI client initialized with model %s", model_config.model)

            try:
                async with mount_mcp_server(app, tool_registry, tool_executor):
                    yield

            finally:
                await session_memory_service.close_summarization()

    finally:

        await database.close()
        logger.info("Application resources released")
