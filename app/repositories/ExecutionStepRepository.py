from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ExecutionStep import ExecutionStep
from app.repositories.BaseRepository import BaseRepository

"""
Provide persistence operations for recorded execution steps.
"""
class ExecutionStepRepository(BaseRepository[ExecutionStep]):

    """
    Bind the ExecutionStep model to the supplied database session.
    """
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, ExecutionStep)

    """
    Return all execution steps ordered by most recent start time.
    """
    async def find_all(self) -> list[ExecutionStep]:

        stmt = select(ExecutionStep).order_by(ExecutionStep.started_at.desc())

        result = await self.db.scalars(stmt)

        return list(result.all())

    """
    Return an execution's steps by logical sequence.
    """
    async def find_by_execution_id(self, execution_id: UUID) -> list[ExecutionStep]:
        stmt = (
            select(ExecutionStep)
            .where(ExecutionStep.execution_id == execution_id)
            .order_by(ExecutionStep.sequence)
        )
        result = await self.db.scalars(stmt)
        return list(result.all())
