import asyncio
import logging
from uuid import UUID

from anyio import CancelScope
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.dto.agents.AgentResponse import AgentResponse
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.persistence.SessionDTO import SessionCreate, SessionDTO
from app.dto.persistence.SessionUpdateDTO import SessionUpdate
from app.exceptions.custom_exceptions.PersistenceExceptions import (
    ArtifactFileNotFoundError,
    SessionNotFoundError,
)
from app.infraestructure.SessionOperationManager import SessionOperationManager
from app.infraestructure.SummaryService import SummaryService
from app.infraestructure.TokenEstimator import TokenEstimator
from app.mappers.PersistenceMappers import PersistenceMappers
from app.models.Session import Session
from app.repositories.ArtifactRepository import ArtifactRepository
from app.repositories.SessionRepository import SessionRepository
from app.services.ArtifactService import ArtifactService

"""
Manage session metadata and refresh research memory using short database scopes.
"""
class SessionService:

    logger = logging.getLogger(__name__)

    """
    Use a fresh database scope per operation and track background memory updates.
    """
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        operation_manager: SessionOperationManager,
        *,
        summary_service: SummaryService | None = None,
        artifact_service: ArtifactService | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.operation_manager = operation_manager
        self.summary_service = summary_service
        self.artifact_service = artifact_service
        self._summary_tasks: set[asyncio.Task[None]] = set()
        self._token_estimator: TokenEstimator | None = None

    """
    Create a session and return its committed metadata.
    """
    async def create_session(self, request: SessionCreate) -> SessionDTO:
        async with self.session_factory.begin() as db:
            session = Session(title=request.title)
            SessionRepository(db).save(session)
            await db.flush()
            await db.refresh(session)
            result = PersistenceMappers.to_session_dto(session)

        return result

    """
    Return existing session metadata or raise the scoped not-found error.
    """
    async def get_session(self, session_id: UUID) -> SessionDTO:
        async with self.session_factory() as db:
            session = await SessionRepository(db).find_by_id(session_id)
            if session is None:
                raise SessionNotFoundError("Session not found.")

            return PersistenceMappers.to_session_dto(session)

    """
    List research sessions in descending activity order.
    """
    async def get_sessions(self) -> list[SessionDTO]:
        async with self.session_factory() as db:
            sessions = await SessionRepository(db).find_all()
            return [PersistenceMappers.to_session_dto(session) for session in sessions]

    """
    Validate the supplied session or create one with the title supplied by the caller.
    """
    async def resolve_session(self, session_id: UUID | None, *, title: str) -> SessionDTO:
        if session_id is not None:
            return await self.get_session(session_id)

        return await self.create_session(SessionCreate(title=title))

    """
    Schedule a committed execution's memory update independently of the stream.
    """
    def schedule_summarization(
        self,
        session_id: UUID,
        request_message: str,
        response: AgentResponse,
        artifacts: list[ArtifactDTO],
    ) -> None:
        task = asyncio.create_task(
            self.trigger_summarization(session_id, request_message, response, artifacts)
        )
        self._summary_tasks.add(task)
        task.add_done_callback(self._summary_tasks.discard)

    """
    Cancel and await pending memory work before closing the shared clients.
    """
    async def close_summarization(self) -> None:
        tasks = tuple(self._summary_tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    """
    Serialize updates per session and preserve the existing memory on failure.
    Read the latest summary after acquiring the lock and close the read scope before generation.
    """
    async def trigger_summarization(
        self,
        session_id: UUID,
        request_message: str,
        response: AgentResponse,
        artifacts: list[ArtifactDTO],
    ) -> None:

        # Check if the services are initialized
        if self.summary_service is None or self.artifact_service is None:
            return

        async with self.operation_manager.operation(session_id):
            try:
                session = await self.get_session(session_id)
                new_artifacts: list[dict[str, str]] = []

                for artifact in artifacts:
                    try:
                        content = await self.artifact_service.read_artifact_content(artifact)

                    except (ArtifactFileNotFoundError, OSError, UnicodeError):
                        self.logger.warning(
                            "Skipping unreadable session summary artifact | session_id=%s",
                            session_id,
                        )

                        continue

                    new_artifacts.append({
                        "filename": artifact.filename,
                        "reference": artifact.file_path,
                        "content": content,
                    })

                if self._token_estimator is None:
                    self._token_estimator = TokenEstimator(self.summary_service.model_config.model)

                summary = await self.summary_service.summarize_session(
                    {
                        "previous_summary": session.summary,
                        "latest_request": request_message,
                        "final_response": response.content,
                        "research_summary": response.research_summary,
                    },
                    new_artifacts,
                    self._token_estimator,
                )
                if summary is None:
                    self.logger.warning(
                        "Session summary was not updated | session_id=%s", session_id,
                    )
                    return

                async with self.session_factory.begin() as db:
                    updated = await SessionRepository(db).update_summary(session_id, summary)

                    if not updated:
                        raise SessionNotFoundError("Session not found.")
                    
            except SessionNotFoundError:
                # A queued summary can resume after the session has been deleted.
                self.logger.info(
                    "Skipping summary for a deleted session | session_id=%s", session_id,
                )

            except Exception:
                self.logger.exception("Session summary update failed | session_id=%s", session_id)


    """
    Wait for the session lock, then commit the title change or raise a not-found error.
    """
    async def update_session(self, session_id: UUID, request: SessionUpdate) -> SessionDTO:

        async with (
            self.operation_manager.operation(session_id),
            self.session_factory.begin() as db,
        ):

            session = await SessionRepository(db).update_title(
                session_id,
                request.title,
            )

            if session is None:
                raise SessionNotFoundError("Session not found.")

            result = PersistenceMappers.to_session_dto(session)

        return result

    """
    Wait for active session work, then delete the session and its dependent
    records in one transaction. Clean up unreferenced files after commit.
    """
    async def delete_session(self, session_id: UUID) -> None:
        async with self.operation_manager.operation(session_id):
            async with self.session_factory.begin() as db:
                sessions = SessionRepository(db)
                session = await sessions.find_by_id(session_id)
                if session is None:
                    raise SessionNotFoundError("Session not found.")

                artifacts = ArtifactRepository(db)
                references = await artifacts.find_file_references(session_id)
                retained_references: set[str] = set()
                if references:
                    if self.artifact_service is None:
                        raise RuntimeError("Artifact service is required for session cleanup.")
                    retained_references = await artifacts.find_file_references(
                        session_id, exclude_session=True,
                    )

                # PostgreSQL cascades the parent deletion to executions, steps and artifacts.
                await sessions.delete(session)

            if references and self.artifact_service is not None:
                # Finish post-commit cleanup before releasing the lock on client disconnect.
                with CancelScope(shield=True):
                    cleanup = asyncio.create_task(
                        self.artifact_service.remove_files(references, retained_references),
                    )
                    try:
                        await asyncio.shield(cleanup)
                    except asyncio.CancelledError:
                        await cleanup
                        raise
