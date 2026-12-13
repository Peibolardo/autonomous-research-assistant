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
