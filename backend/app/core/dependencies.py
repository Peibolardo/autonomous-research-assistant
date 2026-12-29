import asyncio
from typing import Annotated, cast

from fastapi import Depends, Request

from app.agents.Agent import Agent
from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.database.Database import Database
from app.infraestructure.CredentialEncryptionService import CredentialEncryptionService
from app.infraestructure.SessionOperationManager import SessionOperationManager
from app.mcp.client.MCPClient import MCPClient
from app.mcp.client.MCPServerRegistry import MCPServerRegistry
from app.services.AgentExecutionService import AgentExecutionService
from app.services.AgentService import AgentService
from app.services.ArtifactService import ArtifactService
from app.services.MCPManagementService import MCPManagementService
from app.services.SessionService import SessionService
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry

"""
Retrieve the shared LLM client.
"""
def get_llm_client(request: Request) -> LLMClient:
    return cast(LLMClient, request.app.state.llm_client)


"""
Retrieve the shared MCP client initialized by the application lifespan.
"""
def get_mcp_client(request: Request) -> MCPClient:
    return cast(MCPClient, request.app.state.mcp_client)


"""
Retrieve the default model configuration.
"""
def get_model_config(request: Request) -> ModelConfig:
    return cast(ModelConfig, request.app.state.model_config)


"""
Retrieve the agent configuration initialized by the application lifespan.
"""
def get_agent_config(request: Request) -> AgentConfig:
    return cast(AgentConfig, request.app.state.agent_config)


"""
Retrieve the tool registry initialized by the application lifespan.
"""
def get_tool_registry(request: Request) -> ToolRegistry:
    return request.app.state.tool_registry


"""
Retrieve the shared executor that uses the application tool registry.
"""
def get_tool_executor(request: Request) -> ToolExecutor:
    return request.app.state.tool_executor


"""
Create an agent for the request using the shared LLM and MCP clients and
model and agent configurations. AgentService supplies the run's tool registry.
"""
def get_agent(
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    mcp_client: Annotated[MCPClient, Depends(get_mcp_client)],
    config: Annotated[ModelConfig, Depends(get_model_config)],
    agent_config: Annotated[AgentConfig, Depends(get_agent_config)],

) -> Agent:
    
    return Agent(
        llm_client=llm_client,
        mcp_client=mcp_client,
        config=config,
        agent_config=agent_config,
    )



"""
Retrieve the database initialized by the application lifespan.
"""
def get_database(request: Request) -> Database:

    return cast(Database, request.app.state.database)


"""
Retrieve the manager shared by session mutations and research runs.
"""
def get_session_operation_manager(request: Request) -> SessionOperationManager:

    return cast(SessionOperationManager, request.app.state.session_operation_manager,)


"""
Provide artifact operations using the shared session factory and local document storage.
"""
def get_artifact_service(database: Annotated[Database, Depends(get_database)]) -> ArtifactService:

    return ArtifactService(database.session_factory, DocumentGeneratorTool.STORAGE_DIR)

"""
Provide session operations backed by the shared async session factory.
"""
def get_session_service(
        database: Annotated[Database, Depends(get_database)],
        operation_manager: Annotated[
            SessionOperationManager, Depends(get_session_operation_manager),
        ],
        artifact_service: Annotated[ArtifactService, Depends(get_artifact_service)],
        ) -> SessionService:
    
    return SessionService(
        database.session_factory, operation_manager=operation_manager,
        artifact_service=artifact_service,
    )


"""
Provide execution persistence backed by the shared async session factory.
"""
def get_agent_execution_service(database: Annotated[Database, Depends(get_database)]) -> AgentExecutionService:

    return AgentExecutionService(database.session_factory)



"""
Retrieve the lifespan service that coordinates background memory updates across requests.
"""
def get_session_memory_service(request: Request) -> SessionService:

    return cast(SessionService, request.app.state.session_memory_service)


"""
Provide request-scoped agent orchestration with access to the shared session memory worker.
"""
def get_agent_service(
    session_service: Annotated[SessionService, Depends(get_session_service)],
    execution_service: Annotated[AgentExecutionService, Depends(get_agent_execution_service)],
    operation_manager: Annotated[SessionOperationManager, Depends(get_session_operation_manager)],
    config: Annotated[ModelConfig, Depends(get_model_config)],
    agent: Annotated[Agent, Depends(get_agent)],
    artifact_service: Annotated[ArtifactService, Depends(get_artifact_service)],
    session_memory_service: Annotated[SessionService, Depends(get_session_memory_service)],
    tool_registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
) -> AgentService:
    
    return AgentService(
        session_service=session_service,
        execution_service=execution_service,
        operation_manager=operation_manager,
        config=config,
        agent=agent,
        artifact_service=artifact_service,
        session_memory_service=session_memory_service,
        tool_registry=tool_registry
    )

"""
Retrieve the lifespan service used to encrypt and decrypt MCP credentials.
"""
def get_credential_encryption_service(request: Request) -> CredentialEncryptionService:
    return cast(CredentialEncryptionService, request.app.state.credential_encryption_service)


"""
Retrieve the live MCP registry shared by outbound tools and management requests.
"""
def get_mcp_registry(request: Request) -> MCPServerRegistry:
    return cast(MCPServerRegistry, request.app.state.mcp_registry)


"""
Retrieve the lock used to serialize MCP configuration changes.
"""
def get_mcp_update_lock(request: Request) -> asyncio.Lock:
    return cast(asyncio.Lock, request.app.state.mcp_update_lock)


"""
Provide request-scoped MCP management using the shared application components.
"""
def get_mcp_management_service(
    database: Annotated[Database, Depends(get_database)],
    registry: Annotated[MCPServerRegistry, Depends(get_mcp_registry)],
    client: Annotated[MCPClient, Depends(get_mcp_client)],
    encryption: Annotated[CredentialEncryptionService, Depends(get_credential_encryption_service)],
    update_lock: Annotated[asyncio.Lock, Depends(get_mcp_update_lock)],
) -> MCPManagementService:
    return MCPManagementService(database.session_factory, registry, client, encryption, update_lock)
