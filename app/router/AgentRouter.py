from typing import Annotated

from fastapi import APIRouter, Depends

from app.agents.Agent import Agent
from app.core.dependencies import get_agent
from app.dto.agents.AgentRequest import AgentRequest
from app.dto.agents.AgentResponse import AgentResponse

router = APIRouter(
    prefix="/agent",
)

"""
Run the agent for the supplied message and return its response.
"""
@router.post("/run", response_model=AgentResponse)
async def generate(
    request: AgentRequest,
    agent: Annotated[Agent, Depends(get_agent)],
) -> AgentResponse:


    return await agent.run(request.message)
