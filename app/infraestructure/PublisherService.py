import asyncio
from collections.abc import AsyncIterator

from app.dto.events.ExecutionEvent import ExecutionEvent

"""
Buffer execution events in order for one stream consumer.
"""
class PublisherService:

    """
    Create a queue for one execution.
    """
    def __init__(self) -> None:
        self._queue: asyncio.Queue[ExecutionEvent | None] = (
            asyncio.Queue()
        )

    """
    Enqueue an execution event for the stream consumer.
    """
    async def publish(self, event: ExecutionEvent) -> None:
        await self._queue.put(event)

    """
    Yield buffered events until the close marker arrives.
    """
    async def subscribe(self) -> AsyncIterator[ExecutionEvent]:

        while True:

            event = await self._queue.get()

            if event is None:
                break

            yield event

    """
    Signal end of stream after the queued events have been read.
    """
    async def close(self) -> None:

        await self._queue.put(None)