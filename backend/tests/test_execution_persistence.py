import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, Mock
from uuid import UUID, uuid4

import pytest
import tiktoken
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.database.Base import Base
from app.dto.agents.AgentResponse import AgentResponse
from app.dto.events.ExecutionEvent import ToolErrorEvent
from app.dto.llms.LLMResponse import LLMResponse
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.persistence.SessionDTO import SessionCreate
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.enums.ExecutionStatus import ExecutionStatus
from app.exceptions.custom_exceptions.PersistenceExceptions import (
    ExecutionStateError,
    SessionNotFoundError,
)
from app.infraestructure.SessionOperationManager import SessionOperationManager
from app.infraestructure.SummaryService import SummaryService
from app.mappers.PersistenceMappers import PersistenceMappers
from app.models.AgentExecution import AgentExecution
from app.services.AgentExecutionService import AgentExecutionService
from app.services.ArtifactService import ArtifactService
from app.services.SessionService import SessionService


def response() -> AgentResponse:
    return AgentResponse.model_validate({
        "id": "provider-id", "model": "mock-model", "status": "partial",
        "termination_reason": "iteration_limit", "llm_status": "completed", "content": "Result",
        "usage": {"total_tokens": 25}, "iterations": 2, "tool_execution_count": {"failed_tools": 1},
        "total_execution_time": 0.1, "execution_times": {"tools_execution_time": 0.1},
    })


def step_event(execution_id: UUID) -> ToolErrorEvent:
    return ToolErrorEvent(
        execution_id=execution_id, step_id=uuid4(), iteration=1, sequence=2,
        tool_name="calculator", tool_call_id="tool-call", error_code="execution_failed",
        started_at=datetime.now(UTC), execution_time=0.1,
    )


def test_step_mapper_round_trips_operation_id_and_public_error_payload() -> None:
    execution_id = uuid4()
    event = step_event(execution_id)
    dto = PersistenceMappers.from_step_event(event)
    row = PersistenceMappers.to_step(execution_id, dto)
    assert row.id == event.step_id and row.sequence == event.sequence
    assert row.input_data == {"tool_name": "calculator", "tool_call_id": "tool-call"}
    assert row.output_data == {"error_code": "execution_failed"}
    assert PersistenceMappers.to_step_dto(row) == dto


def test_finalization_hands_child_writes_and_failures_to_one_transaction() -> None:
    db = MagicMock(spec=AsyncSession)
    factory = MagicMock()
    scope = factory.begin.return_value
    scope.__aenter__.return_value = db
    row = AgentExecution(id=uuid4(), session_id=uuid4(), status="running")
    db.get.return_value = row
    failure = RuntimeError("session activity update failed")
    db.execute.side_effect = failure
    service = AgentExecutionService(factory)
    artifact = ArtifactDTO(
        filename="report.md", file_path="report.md", artifact_type="markdown",
    )
    step = PersistenceMappers.from_step_event(step_event(row.id))

    with pytest.raises(RuntimeError, match="activity update failed"):
        asyncio.run(service.finalize_execution(row.id, response(), [step], [artifact]))

    # The transaction sees the original exception and owns commit/rollback for all child rows.
    factory.begin.assert_called_once_with()
    db.get.assert_awaited_once_with(AgentExecution, row.id, with_for_update=True)
    saved_execution_ids = [entry.args[0][0].execution_id for entry in db.add_all.call_args_list]
    assert saved_execution_ids == [row.id, row.id]
    assert scope.__aexit__.await_args.args[:2] == (RuntimeError, failure)
    db.commit.assert_not_awaited()


def test_postgresql_lifecycle_and_atomic_rollback_in_isolated_schema(
    tmp_path: Path, tokenizer_encoding: tiktoken.Encoding,
) -> None:
    database_url = os.environ.get("ARA_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip(
            "Set ARA_TEST_DATABASE_URL to run against a dedicated PostgreSQL test database."
        )

    async def verify(url: str) -> None:
        schema = f"ara_regression_{uuid4().hex}"
        admin = create_async_engine(url)
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        created = False
        try:
            async with admin.begin() as conn:
                await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            created = True
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            factory = async_sessionmaker(engine, expire_on_commit=False)
            operation_manager = SessionOperationManager()
            sessions = SessionService(factory, operation_manager)
            service = AgentExecutionService(factory)
            session = await sessions.create_session(SessionCreate(title="Regression"))
            assert await sessions.resolve_session(session.id, title="Unused") == session
            with pytest.raises(SessionNotFoundError):
                await sessions.get_session(uuid4())

            execution_id = await service.start_execution(session.id, "Question", "mock-model")
            assert (await service.get_execution(execution_id)).status is ExecutionStatus.RUNNING
            second = PersistenceMappers.from_step_event(step_event(execution_id))
            first = second.model_copy(update={"step_id": uuid4(), "sequence": 1})
            duplicate = second.model_copy(update={"step_id": uuid4()})
            artifact = ArtifactDTO(
                filename="report.md", file_path="report.md", artifact_type="markdown",
            )
            with pytest.raises(IntegrityError):
                await service.finalize_execution(
                    execution_id, response(), [second, duplicate], [artifact],
                )
            assert (await service.get_execution(execution_id)).status is ExecutionStatus.RUNNING
            assert await service.get_execution_steps(execution_id) == []
            assert await service.get_execution_artifacts(execution_id) == []
            assert await sessions.get_session(session.id) == session

            final = await service.finalize_execution(
                execution_id, response(), [second, first], [artifact], context_compressions=1,
            )
            assert final.status is ExecutionStatus.PARTIAL
            assert final.token_usage == response().usage
            assert await service.get_execution_steps(execution_id) == [first, second]
            stored, = await service.get_execution_artifacts(execution_id)
            assert stored.id is not None and stored.filename == artifact.filename
            assert final.completed_at is not None
            updated_session = await sessions.get_session(session.id)
            assert updated_session.updated_at == max(session.updated_at, final.completed_at)
            with pytest.raises(ExecutionStateError):
                await service.fail_execution(execution_id)

            failed_id = await service.start_execution(session.id, "Another question", "mock-model")
            failed = await service.fail_execution(failed_id, AgentTerminationReason.LLM_FAILURE)
            assert failed.status is ExecutionStatus.FAILED
            assert failed.completed_at is not None
            assert await service.get_execution_steps(failed_id) == []
            assert await service.get_execution_artifacts(failed_id) == []

            llm = Mock(spec=LLMClient)
            llm.generate.return_value = LLMResponse(
                id="summary", model=final.model, status="completed", output_text="Research memory",
                output_items=[], usage=None,
            )
            artifact_service = ArtifactService(factory, tmp_path)
            (tmp_path / stored.filename).write_text("Saved artifact finding", encoding="utf-8")
            memory = SessionService(
                factory,
                operation_manager,
                summary_service=SummaryService(llm, ModelConfig(), AgentConfig()),
                artifact_service=artifact_service,
            )
            assert await artifact_service.get_recent_artifacts_by_session_id(session.id, 2) == [
                stored,
            ]
            last_activity = (await sessions.get_session(session.id)).updated_at
            await memory.trigger_summarization(session.id, "Question", response(), [stored])

            remembered = await sessions.get_session(session.id)
            assert remembered.summary == "Research memory"
            assert remembered.updated_at == last_activity
            assert await service.get_execution(execution_id) == final
            llm.generate.assert_awaited_once()
            assert [item.id for item in await service.get_session_executions(session.id)] == [
                failed_id, execution_id,
            ]
        finally:
            await engine.dispose()
            if created:
                async with admin.begin() as conn:
                    await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()

    asyncio.run(verify(database_url))
