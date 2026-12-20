from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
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

    """
    Advance session activity without overwriting a later timestamp from another execution.
    """
    async def touch(self, session_id: UUID, updated_at: datetime) -> None:
        stmt = (
            update(Session)
            .where(Session.id == session_id)
            .values(updated_at=func.greatest(Session.updated_at, updated_at))
        )
        await self.db.execute(stmt)

    """
    Save session memory without changing the last execution activity timestamp.
    """
    async def update_summary(self, session_id: UUID, summary: str) -> bool:
        stmt = (
            update(Session)
            .where(Session.id == session_id)
            .values(summary=summary, updated_at=Session.updated_at)
            .returning(Session.id)
        )
        return await self.db.scalar(stmt) is not None

    """
    Update the title and return the updated session, or None if the ID is missing.
    """
    async def update_title(self, session_id: UUID, title: str) -> Session | None:

        stmt = (
            update(Session)
            .where(Session.id == session_id)
            .values(title=title)
            .returning(Session)
        )

        return await self.db.scalar(stmt)
