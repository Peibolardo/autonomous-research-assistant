from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.Session import Session
from app.repositories.BaseRepository import BaseRepository

"""
Provide persistence operations for research sessions.
"""
class SessionRepository(BaseRepository[Session]):

    """
    Bind the Session model to the supplied database session.
    """
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, Session)

    """
    Return all research sessions ordered by most recent update.
    """
    async def find_all(self) -> list[Session]:

        stmt = select(Session).order_by(Session.updated_at.desc())

        result = await self.db.scalars(stmt)

        return list(result.all())
