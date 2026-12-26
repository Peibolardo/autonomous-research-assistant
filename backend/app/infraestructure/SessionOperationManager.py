import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID

"""
Track one session lock and the operations holding or waiting for it.
"""
@dataclass
class SessionLock:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    references: int = 0

"""
Serialize mutations for each session independently within one event loop.
"""
class SessionOperationManager:

    """
    Initialize the registry for the active and queued session operations.
    """
    def __init__(self) -> None:
        self._locks: dict[UUID, SessionLock] = {}

    """
    Wait for the session lock and release its reference even on cancellation.
    Callers must acquire the lock only once per operation.
    """
    @asynccontextmanager
    async def operation(self, session_id: UUID) -> AsyncGenerator[None, None]:

        session_lock = self._locks.setdefault(session_id, SessionLock(), )

        # Count waiters before awaiting the lock so they keep the same entry.
        session_lock.references += 1

        try:
            async with session_lock.lock:
                yield

        finally:
            session_lock.references -= 1

            if session_lock.references == 0:
                self._locks.pop(session_id, None)