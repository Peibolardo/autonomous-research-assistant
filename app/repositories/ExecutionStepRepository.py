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
