from collections.abc import AsyncGenerator
from contextlib import aclosing

from app.dto.events.ExecutionEvent import ExecutionEvent

"""
Serialize execution events as SSE frames using their enum value as the event name.
"""
class SerializeService:

    """
    Encode one event as an SSE frame with its enum value as the event name.
    """
    @staticmethod
    def serialize_event(event: ExecutionEvent) -> str:
        return (
            f"event: {event.type.value}\n"
            f"data: {event.model_dump_json()}\n\n"
        )

    """
    Serialize events and close the execution generator when the response ends.
    """
    @staticmethod
    async def serialize_stream(
        events: AsyncGenerator[ExecutionEvent, None],
    ) -> AsyncGenerator[str, None]:

        async with aclosing(events):
            async for event in events:
                yield SerializeService.serialize_event(event)