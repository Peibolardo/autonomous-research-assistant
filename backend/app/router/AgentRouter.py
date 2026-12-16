from collections.abc import AsyncGenerator
from typing import Annotated

from anyio import CancelScope
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from starlette.types import Send

from app.core.dependencies import get_agent_service
from app.dto.agents.AgentRequest import AgentRequest
from app.infraestructure.SerializeService import SerializeService
from app.services.AgentService import AgentService

router = APIRouter(
    prefix="/agent",
)


"""
Close the event stream even when the response cannot send its next frame.
"""
class AgentStreamingResponse(StreamingResponse):

    def __init__(self, events: AsyncGenerator[str, None]) -> None:
        super().__init__(
            events, media_type="text/event-stream", headers={"Cache-Control": "no-cache"},
        )
        self.events = events

    """
    Let startup failures use HTTP errors before sending headers and always close the stream.
    """
    async def stream_response(self, send: Send) -> None:
        try:
            # Resolving the session and committing the running row precede the metadata frame.
            first = await anext(self.events, None)

            async def frames() -> AsyncGenerator[str, None]:
                if first is not None:
                    yield first
                    async for frame in self.events:
                        yield frame

            self.body_iterator = frames()
            await super().stream_response(send)
        finally:
            with CancelScope(shield=True):
                await self.events.aclose()


"""
Stream the agent service's execution events as SSE frames.
"""
@router.post("/run", response_class=StreamingResponse)
async def generate(
    request: AgentRequest,
    agent_service: Annotated[AgentService, Depends(get_agent_service)],
) -> StreamingResponse:

    return AgentStreamingResponse(
        SerializeService.serialize_stream(agent_service.execute_session(request)),
    )
