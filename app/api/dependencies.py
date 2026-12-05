from typing import Annotated, cast

from fastapi import Depends, Request

from app.agents.Agent import Agent
from app.client.LLMClient import LLMClient
from app.config.ModelConfig import ModelConfig

"""
Retrieve the shared LLM client.
"""
def get_llm_client(request: Request) -> LLMClient:
    return cast(LLMClient, request.app.state.llm_client)


"""
Retrieve the default model configuration.
"""
def get_model_config(request: Request) -> ModelConfig:
    return cast(ModelConfig, request.app.state.model_config)

"""
Retrieve the shared Agent instance.
This function is used to access an Agent instance that is initialized with the shared LLM client
and model configuration.
It uses FastAPI's dependency injection system to provide the Agent instance to API endpoints or
other components
"""
def get_agent(
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    config: Annotated[ModelConfig, Depends(get_model_config)],
) -> Agent:
    return Agent(
        llm_client=llm_client,
        config=config,
    )

def get_tool_registry(request: Request) -> ToolRegistry:
    return request.app.state.tool_registry


def get_tool_executor(request: Request) -> ToolExecutor:
    return request.app.state.tool_executor
