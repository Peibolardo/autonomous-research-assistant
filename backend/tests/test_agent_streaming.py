import asyncio
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from anyio import CancelScope
from fastapi.testclient import TestClient
from starlette.types import Message
from stream_support import answer

from app.agents.Agent import Agent
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.core.dependencies import get_agent_service
from app.dto.agents.AgentRequest import AgentRequest
from app.dto.agents.AgentResponse import AgentResponse
from app.dto.events.ExecutionEvent import (
    ArtifactCreatedEvent,
    DoneEvent,
    ErrorEvent,
    ExecutionEvent,
    IterationStartedEvent,
    MetadataEvent,
    ToolCompletedEvent,
)
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.persistence.SessionDTO import SessionDTO
from app.enums.AgentStatus import AgentStatus
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.exceptions.custom_exceptions.AgentExceptions import AgentTimeoutError
from app.exceptions.custom_exceptions.PersistenceExceptions import (
    ExecutionStateError,
    SessionNotFoundError,
)
from app.infraestructure.PublisherService import PublisherService
from app.infraestructure.SerializeService import SerializeService
from app.infraestructure.SessionOperationManager import SessionOperationManager
from app.main import app
from app.router.AgentRouter import AgentStreamingResponse
from app.services.AgentExecutionService import AgentExecutionService
from app.services.AgentService import AgentService
from app.services.ArtifactService import ArtifactService
from app.services.SessionService import SessionService
from app.tools.ToolRegistry import ToolRegistry

REQUEST = AgentRequest(message="Research this")


@pytest.fixture
def lifecycle() -> tuple[AgentService, Mock, Mock]:
    sessions = Mock(spec=SessionService)
    now = datetime.now(UTC)
    sessions.resolve_session.return_value = SessionDTO(
        id=uuid4(), title="Research", summary=None, created_at=now, updated_at=now,
    )
    sessions.get_session.return_value = sessions.resolve_session.return_value
    executions = Mock(spec=AgentExecutionService)
    executions.start_execution.return_value = uuid4()
    agent = Mock(spec=Agent)
    artifacts = Mock(spec=ArtifactService)
    artifacts.get_recent_artifacts_by_session_id.return_value = []
    agent.agent_config = AgentConfig()
    return AgentService(
        sessions, executions, SessionOperationManager(), ModelConfig(), agent, ToolRegistry(),
        artifact_service=artifacts, session_memory_service=sessions,
    ), agent, executions


@pytest.mark.parametrize("status", [AgentStatus.COMPLETED, AgentStatus.PARTIAL])
def test_done_waits_for_atomic_finalization_with_collected_records(
    lifecycle: tuple[AgentService, Mock, Mock], status: AgentStatus,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, agent, executions = lifecycle
    artifact = ArtifactDTO(filename="report.md", file_path="report.md", artifact_type="markdown")
    step_id = uuid4()

    async def run(
        *, message: str, execution_id: UUID, publisher: PublisherService,
        session_summary: str | None, artifact_context: str | None, tool_registry: ToolRegistry,
    ) -> AgentResponse:
        executions.start_execution.assert_awaited_once()
        await publisher.publish(ToolCompletedEvent(
            execution_id=execution_id, step_id=step_id, iteration=1, sequence=2,
            started_at=datetime.now(UTC), execution_time=0.1,
            tool_name="document_generation", tool_call_id="doc",
        ))
        await publisher.publish(ArtifactCreatedEvent(
            execution_id=execution_id, iteration=1, operation_id=str(step_id), artifact=artifact,
        ))
        return answer(status)

    async def verify() -> None:
        commit_started = asyncio.Event()
        commit_allowed = asyncio.Event()
        memory_started = asyncio.Event()
        memory_finished = asyncio.Event()
        service.session_memory_service = SessionService(Mock(), service.operation_manager)

        async def trigger(*args: object) -> None:
            memory_started.set()
            try:
                await asyncio.Event().wait()
            finally:
                memory_finished.set()

        memory_trigger = AsyncMock(side_effect=trigger)
        monkeypatch.setattr(service.session_memory_service, "trigger_summarization", memory_trigger)

        async def finalize(**kwargs: object) -> None:
            commit_started.set()
            await commit_allowed.wait()

        executions.finalize_execution.side_effect = finalize
        agent.run.side_effect = run
        stream = service.execute_session(REQUEST)
        assert isinstance(await anext(stream), MetadataEvent)
        assert isinstance(await anext(stream), ToolCompletedEvent)
        assert isinstance(await anext(stream), ArtifactCreatedEvent)
        terminal = asyncio.create_task(anext(stream))
        await asyncio.wait_for(commit_started.wait(), 2)
        assert not terminal.done()  # A blocked commit must also block the terminal event.
        assert not service.session_memory_service._summary_tasks
        commit_allowed.set()
        done = await asyncio.wait_for(terminal, 2)
        assert isinstance(done, DoneEvent) and done.status.value == status.value
        await asyncio.wait_for(memory_started.wait(), 2)
        assert not memory_finished.is_set()
        memory_trigger.assert_awaited_once_with(
            executions.start_execution.await_args.args[0], REQUEST.message, done.response,
            [artifact],
        )
        await service.session_memory_service.close_summarization()
        assert memory_finished.is_set()
        await stream.aclose()  # Disconnection after Done must not overwrite the committed result.
        executions.fail_execution.assert_not_awaited()
        kwargs = executions.finalize_execution.await_args.kwargs
        assert kwargs["steps"][0].step_id == step_id and kwargs["steps"][0].sequence == 2
        assert kwargs["artifacts"] == [artifact]
        assert kwargs["context_compressions"] == 2 and kwargs["tool_calls_count"] == 1
        assert kwargs["research_summary"] == "Saved summary"

    asyncio.run(verify())


@pytest.mark.parametrize("case", ["agent", "finalization", "unexpected_status"])
def test_failed_stream_persists_once_before_terminal_error(
    lifecycle: tuple[AgentService, Mock, Mock], case: str,
) -> None:
    service, agent, executions = lifecycle
    if case == "agent":
        agent.run.side_effect = AgentTimeoutError("Agent execution timed out.")
    else:
        agent.run.return_value = answer(AgentStatus.EXECUTION if case == "unexpected_status"
                                        else AgentStatus.COMPLETED)
    if case == "finalization":
        executions.finalize_execution.side_effect = RuntimeError("private database error")

    async def verify() -> None:
        stream = service.execute_session(REQUEST)
        assert isinstance(await anext(stream), MetadataEvent)
        terminal = await asyncio.wait_for(anext(stream), 2)
        assert isinstance(terminal, ErrorEvent)
        assert "private" not in terminal.error
        if case == "agent":
            assert terminal.termination_reason is AgentTerminationReason.TIMEOUT
        executions.fail_execution.assert_awaited_once()
        await stream.aclose()
        executions.fail_execution.assert_awaited_once()
        assert executions.finalize_execution.await_count == int(case == "finalization")
        getattr(service.session_memory_service, "schedule_summarization").assert_not_called()

    asyncio.run(verify())


@pytest.mark.parametrize("case", ["close", "cancel", "send_disconnect"])
def test_disconnect_stops_producer_and_finishes_failure_cleanup(
    lifecycle: tuple[AgentService, Mock, Mock], case: str,
) -> None:
    service, agent, executions = lifecycle

    async def verify() -> None:
        began = asyncio.Event()
        stopped = asyncio.Event()

        async def run(**kwargs: object) -> None:
            began.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        async def mark_failed(**kwargs: object) -> None:
            # Exercise shielding at an actual cancellation checkpoint.
            await asyncio.sleep(0)
            assert stopped.is_set()
            assert kwargs["termination_reason"] is AgentTerminationReason.CANCELLED

        agent.run.side_effect = run
        executions.fail_execution.side_effect = mark_failed
        stream = service.execute_session(REQUEST)
        if case == "send_disconnect":
            response = AgentStreamingResponse(SerializeService.serialize_stream(stream))

            async def send(message: Message) -> None:
                if message["type"] == "http.response.body":
                    await asyncio.wait_for(began.wait(), 2)
                    raise OSError("Client disconnected")

            with pytest.raises(OSError, match="Client disconnected"):
                await response.stream_response(send)
        else:
            assert isinstance(await anext(stream), MetadataEvent)
            await asyncio.wait_for(began.wait(), 2)
            if case == "close":
                await stream.aclose()
            else:
                with CancelScope() as scope:
                    scope.cancel()
                    await anext(stream)

        assert stopped.is_set()
        getattr(service.session_memory_service, "schedule_summarization").assert_not_called()
        executions.finalize_execution.assert_not_awaited()
        executions.fail_execution.assert_awaited_once()

    asyncio.run(verify())


@pytest.mark.parametrize("committed", [False, True])
def test_cancellation_during_finalization_respects_a_committed_result(
    lifecycle: tuple[AgentService, Mock, Mock], committed: bool,
) -> None:
    service, agent, executions = lifecycle

    async def verify() -> None:
        finalizing = asyncio.Event()
        agent.run.return_value = answer()

        async def finalize(**kwargs: object) -> None:
            finalizing.set()
            await asyncio.Event().wait()

        executions.finalize_execution.side_effect = finalize
        if committed:
            executions.fail_execution.side_effect = ExecutionStateError(
                "Execution is no longer running."
            )
        stream: AsyncGenerator[ExecutionEvent, None] = service.execute_session(REQUEST)
        assert isinstance(await anext(stream), MetadataEvent)
        pending = asyncio.create_task(anext(stream))
        await asyncio.wait_for(finalizing.wait(), 2)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        executions.fail_execution.assert_awaited_once_with(
            execution_id=executions.start_execution.return_value,
            termination_reason=AgentTerminationReason.CANCELLED,
        )

    asyncio.run(verify())



def test_concurrent_streams_share_no_events_or_publisher(
    lifecycle: tuple[AgentService, Mock, Mock],
) -> None:
    service, agent, executions = lifecycle
    execution_ids = [uuid4(), uuid4()]
    executions.start_execution.side_effect = execution_ids

    async def verify() -> None:
        publishers: list[PublisherService] = []
        both_started = asyncio.Event()

        async def run(
            *, message: str, execution_id: UUID, publisher: PublisherService,
            session_summary: str | None, artifact_context: str | None, tool_registry: ToolRegistry,
        ) -> AgentResponse:
            publishers.append(publisher)
            if len(publishers) == 2:
                both_started.set()
            await both_started.wait()
            await publisher.publish(IterationStartedEvent(
                execution_id=execution_id, iteration=int(message),
            ))
            return answer()

        async def collect(message: str) -> list[ExecutionEvent]:
            return [
                event async for event in service.execute_session(AgentRequest(session_id=uuid4(), message=message))
            ]

        agent.run.side_effect = run
        first, second = await asyncio.wait_for(asyncio.gather(collect("1"), collect("2")), 2)
        assert publishers[0] is not publishers[1]
        for events, iteration in ((first, 1), (second, 2)):
            assert all(event.execution_id == events[0].execution_id for event in events)
            start = events[1]
            assert isinstance(start, IterationStartedEvent) and start.iteration == iteration
            assert isinstance(events[-1], DoneEvent)

    asyncio.run(verify())



def test_unknown_session_returns_http_error_before_the_stream_starts(
    lifecycle: tuple[AgentService, Mock, Mock], monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, agent, executions = lifecycle
    sessions = Mock(spec=SessionService)
    sessions.get_session.side_effect = SessionNotFoundError("Session not found.")
    monkeypatch.setattr(service, "session_service", sessions)
    monkeypatch.setitem(app.dependency_overrides, get_agent_service, lambda: service)

    client = TestClient(app)
    try:
        result = client.post("/agent/run", json={"session_id": str(uuid4()), "message": "Test"})
    finally:
        client.close()

    assert result.status_code == 404
    assert result.json() == {"error": "Session not found."}
    agent.run.assert_not_awaited()
    executions.start_execution.assert_not_awaited()
