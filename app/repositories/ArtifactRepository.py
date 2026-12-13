from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.Artifact import Artifact
from app.repositories.BaseRepository import BaseRepository

"""
Provide persistence operations for generated artifact records.
"""
class ArtifactRepository(BaseRepository[Artifact]):

    """
    Bind the Artifact model to the supplied database session.
    """
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, Artifact)

    """
    Return all artifacts ordered by most recent creation.
    """
    async def find_all(self) -> list[Artifact]:

        stmt = select(Artifact).order_by(Artifact.created_at.desc())

        result = await self.db.scalars(stmt)

        return list(result.all())

    """
    Return an execution's artifact metadata, newest first.
    """
    async def find_by_execution_id(self, execution_id: UUID) -> list[Artifact]:
        stmt = (
            select(Artifact)
            .where(Artifact.execution_id == execution_id)
            .order_by(Artifact.created_at.desc(), Artifact.id)
        )
        result = await self.db.scalars(stmt)
        return list(result.all())
