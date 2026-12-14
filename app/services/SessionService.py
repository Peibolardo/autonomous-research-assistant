from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.dto.persistence.SessionDTO import SessionCreate, SessionDTO
from app.exceptions.custom_exceptions.PersistenceExceptions import SessionNotFoundError
from app.mappers.PersistenceMappers import PersistenceMappers
from app.models.Session import Session
from app.repositories.SessionRepository import SessionRepository

"""
Create and read session metadata in short database scopes.
"""
class SessionService:

    """
    Keep the lifespan session factory and open a fresh session per operation.
    """
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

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
