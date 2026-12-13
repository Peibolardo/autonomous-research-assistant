from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.AgentExecution import AgentExecution
from app.repositories.BaseRepository import BaseRepository

"""
Provide persistence operations for agent executions.
"""
class AgentExecutionRepository(BaseRepository[AgentExecution]):

    """
    Bind the AgentExecution model to the supplied database session.
    """
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, AgentExecution)

    """
    Return all agent executions ordered by most recent creation.
    """
    async def find_all(self) -> list[AgentExecution]:

        stmt = select(AgentExecution).order_by(AgentExecution.created_at.desc())

        result = await self.db.scalars(stmt)

        return list(result.all())

    """
    Retrieve an execution under a row lock for a terminal state transition.
    """
    async def find_by_id_for_update(self, execution_id: UUID) -> AgentExecution | None:
        return await self.db.get(AgentExecution, execution_id, with_for_update=True)

    """
    Return executions belonging to a session, newest first.
    """
    async def find_by_session_id(self, session_id: UUID) -> list[AgentExecution]:
        stmt = (
            select(AgentExecution)
            .where(AgentExecution.session_id == session_id)
            .order_by(AgentExecution.created_at.desc(), AgentExecution.id)
        )
        result = await self.db.scalars(stmt)
        return list(result.all())
