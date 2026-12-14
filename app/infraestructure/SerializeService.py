from collections.abc import AsyncIterator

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
    Serialize each incoming event as it arrives.
    """
    @staticmethod
    async def serialize_stream(events: AsyncIterator[ExecutionEvent]) -> AsyncIterator[str]:

        async for event in events:
            yield SerializeService.serialize_event(event)