import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.dto.agents.AgentResponse import AgentResponse
from app.dto.persistence.AgentExecutionDTO import AgentExecutionDTO
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.persistence.ExecutionStepDTO import ExecutionStepDTO
from app.enums.AgentStatus import AgentStatus
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.enums.ExecutionStatus import ExecutionStatus
from app.exceptions.custom_exceptions.PersistenceExceptions import (
    ExecutionNotFoundError,
    ExecutionStateError,
    SessionNotFoundError,
)
from app.mappers.PersistenceMappers import PersistenceMappers
from app.models.AgentExecution import AgentExecution
from app.repositories.AgentExecutionRepository import AgentExecutionRepository
from app.repositories.ArtifactRepository import ArtifactRepository
from app.repositories.ExecutionStepRepository import ExecutionStepRepository
from app.repositories.SessionRepository import SessionRepository

"""
Coordinate execution persistence without retaining a session between lifecycle operations.
"""
class AgentExecutionService:

    logger = logging.getLogger(__name__)

    """
    Use the shared factory to scope each lifecycle transaction and history query.
    """
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    """
    Commit the initial running execution before the agent performs external work.
    """
    async def start_execution(self, session_id: UUID, message: str, model: str) -> UUID:
        async with self.session_factory.begin() as db:
            if await SessionRepository(db).find_by_id(session_id) is None:
                raise SessionNotFoundError("Session not found.")

            execution = AgentExecution(
                session_id=session_id,
                request_message=message,
                model=model,
                status=ExecutionStatus.RUNNING.value,
            )

            self.logger.info("Started execution set status to %s", execution.status)

            AgentExecutionRepository(db).save(execution)
            await db.flush()
            execution_id = execution.id

        return execution_id

    """
    Commit the final result, child records, and session activity together.
    Use the run's actual invocation counts for steps that AgentResponse does not count directly.
    """
    async def finalize_execution(
        self,
        execution_id: UUID,
        response: AgentResponse,
        steps: Sequence[ExecutionStepDTO],
        artifacts: Sequence[ArtifactDTO],
        *,
        context_compressions: int = 0,
        tool_calls_count: int = 0,
        research_summary: str | None = None,
    ) -> AgentExecutionDTO:
        if response.status not in (AgentStatus.COMPLETED, AgentStatus.PARTIAL):
            raise ExecutionStateError("Only completed or partial results can be finalized.")

        async with self.session_factory.begin() as db:
            execution = await self._get_execution(db, execution_id, for_update=True)
            PersistenceMappers.apply_response(
                execution,
                response,
                context_compressions=context_compressions,
                tool_calls_count=tool_calls_count,
                research_summary=research_summary,
            )
            completed_at = datetime.now(UTC)
            execution.completed_at = completed_at

            ExecutionStepRepository(db).save_all([
                PersistenceMappers.to_step(execution_id, step) for step in steps
            ])
            ArtifactRepository(db).save_all([
                PersistenceMappers.to_artifact(execution_id, artifact) for artifact in artifacts
            ])
            await SessionRepository(db).touch(execution.session_id, completed_at)
            result = PersistenceMappers.to_execution_dto(execution)

        return result

    """
    Commit a failed execution outcome without writing intermediate steps or artifacts.
    """
    async def fail_execution(
        self, execution_id: UUID, termination_reason: AgentTerminationReason | None = None,
    ) -> AgentExecutionDTO:
        async with self.session_factory.begin() as db:
            execution = await self._get_execution(db, execution_id, for_update=True)
            execution.status = ExecutionStatus.FAILED.value
            execution.termination_reason = (
                termination_reason.value if termination_reason is not None else None
            )
            execution.completed_at = datetime.now(UTC)
            result = PersistenceMappers.to_execution_dto(execution)

        return result

    """
    Retrieve persisted execution details without loading its child records.
    """
    async def get_execution(self, execution_id: UUID) -> AgentExecutionDTO:
        async with self.session_factory() as db:
            execution = await self._get_execution(db, execution_id)
            return PersistenceMappers.to_execution_dto(execution)

    """
    Retrieve executions for a session, newest first.
    """
    async def get_session_executions(self, session_id: UUID) -> list[AgentExecutionDTO]:
        async with self.session_factory() as db:
            if await SessionRepository(db).find_by_id(session_id) is None:
                raise SessionNotFoundError("Session not found.")

            executions = await AgentExecutionRepository(db).find_by_session_id(session_id)
            return [PersistenceMappers.to_execution_dto(execution) for execution in executions]

    """
    Retrieve an execution's separately stored steps in logical sequence order.
    """
    async def get_execution_steps(self, execution_id: UUID) -> list[ExecutionStepDTO]:
        async with self.session_factory() as db:
            await self._get_execution(db, execution_id)
            steps = await ExecutionStepRepository(db).find_by_execution_id(execution_id)
            return [PersistenceMappers.to_step_dto(step) for step in steps]

    """
    Retrieve an execution's artifact metadata.
    """
    async def get_execution_artifacts(self, execution_id: UUID) -> list[ArtifactDTO]:
        async with self.session_factory() as db:
            await self._get_execution(db, execution_id)
            artifacts = await ArtifactRepository(db).find_by_execution_id(execution_id)
            return [PersistenceMappers.to_artifact_dto(artifact) for artifact in artifacts]

    """
    Require an existing execution and serialize competing terminal writes using a row lock.
    """
    async def _get_execution(
        self, db: AsyncSession, execution_id: UUID, *, for_update: bool = False,
    ) -> AgentExecution:
        repository = AgentExecutionRepository(db)
        execution = (
            await repository.find_by_id_for_update(execution_id)
            if for_update
            else await repository.find_by_id(execution_id)
        )
        if execution is None:
            raise ExecutionNotFoundError("Execution not found.")
        if for_update and execution.status != ExecutionStatus.RUNNING.value:
            raise ExecutionStateError("Execution is no longer running.")

        return execution
