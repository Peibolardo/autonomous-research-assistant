from typing import Annotated
import logging
from fastapi import APIRouter, Depends

from app.agents.Agent import Agent
from app.api.dependencies import get_agent
from app.dto.AgentRequest import AgentRequest
from app.dto.AgentResponse import AgentResponse

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/agent",
    )


@router.post("/run", response_model=AgentResponse)
async def generate(
    request: AgentRequest,
    agent: Annotated[Agent, Depends(get_agent)],
) -> AgentResponse:

    response = await agent.run(request.message)

    return AgentResponse(
        id=response.id,
        model=response.model,
        status=response.status,
        content=response.output_text,
        usage=response.usage,
        incomplete_reason=response.incomplete_reason,
    )