import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID


@dataclass
class SessionLock:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    references: int = 0

"""
Class to manage locks between operation executions to avoid race condition
Ex: execute session and remove session
"""
class SessionOperationManager:

    def __init__(self) -> None:
        self._locks: dict[UUID, SessionLock] = {}

    @asynccontextmanager
    async def operation(self, session_id: UUID) -> AsyncGenerator[None, None]:

        session_lock = self._locks.setdefault(session_id, SessionLock(), )

        session_lock.references += 1

        try:
            async with session_lock.lock:
                yield

        finally:
            session_lock.references -= 1

            if session_lock.references == 0:
                self._locks.pop(session_id, None)