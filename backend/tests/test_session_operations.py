import asyncio
from uuid import uuid4

import pytest

from app.infraestructure.SessionOperationManager import SessionOperationManager


def test_session_operations_keep_one_lock_for_waiters_and_allow_other_sessions() -> None:
    async def verify() -> None:
        manager = SessionOperationManager()
        session_id, other_session_id = uuid4(), uuid4()
        waiting = asyncio.Event()
        entered = asyncio.Event()
        release = asyncio.Event()

        async def queued() -> None:
            waiting.set()
            async with manager.operation(session_id):
                entered.set()
                await release.wait()

        async with asyncio.timeout(3):
            async with manager.operation(session_id):
                original = manager._locks[session_id]
                waiter = asyncio.create_task(queued())
                await waiting.wait()
                assert not entered.is_set()
                assert manager._locks[session_id] is original
                assert original.references == 2

                async with manager.operation(other_session_id):
                    assert manager._locks[other_session_id] is not original
                    assert not entered.is_set()

            await entered.wait()
            assert manager._locks[session_id] is original
            assert original.references == 1
            release.set()
            await waiter
            assert manager._locks == {}

    asyncio.run(verify())


@pytest.mark.parametrize("waiting_at_cancellation", [False, True])
def test_cancelled_operation_releases_its_lock_reference(waiting_at_cancellation: bool) -> None:
    async def verify() -> None:
        manager = SessionOperationManager()
        session_id = uuid4()
        started = asyncio.Event()

        async def operation() -> None:
            started.set()
            async with manager.operation(session_id):
                await asyncio.Event().wait()

        async def cancel_operation() -> None:
            task = asyncio.create_task(operation())
            await started.wait()
            lock = manager._locks[session_id]
            assert lock.references == (2 if waiting_at_cancellation else 1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            if waiting_at_cancellation:
                assert manager._locks[session_id] is lock
                assert lock.references == 1

        async with asyncio.timeout(3):
            if waiting_at_cancellation:
                async with manager.operation(session_id):
                    await cancel_operation()
            else:
                await cancel_operation()

            assert manager._locks == {}
            async with manager.operation(session_id):
                assert manager._locks[session_id].references == 1

    asyncio.run(verify())


def test_failed_operation_releases_its_lock() -> None:
    async def verify() -> None:
        manager = SessionOperationManager()
        session_id = uuid4()
        with pytest.raises(RuntimeError, match="operation failed"):
            async with manager.operation(session_id):
                raise RuntimeError("operation failed")

        assert manager._locks == {}
        async with manager.operation(session_id):
            assert manager._locks[session_id].lock.locked()

    asyncio.run(verify())
