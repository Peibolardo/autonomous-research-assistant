from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.core.dependencies import get_agent_service
from app.dto.agents.AgentRequest import AgentRequest
from app.infraestructure.SerializeService import SerializeService
from app.services.AgentService import AgentService

router = APIRouter(
    prefix="/agent",
)


"""
Stream the agent service's execution events as SSE frames.
"""
@router.post("/run", response_class=StreamingResponse)
async def generate(
    request: AgentRequest,
    agent_service: Annotated[AgentService, Depends(get_agent_service)],
) -> StreamingResponse:

    return StreamingResponse(
        SerializeService.serialize_stream(agent_service.execute_session(request)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
        },
    )
