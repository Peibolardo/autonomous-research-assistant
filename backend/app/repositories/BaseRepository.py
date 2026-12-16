from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.Base import Base

"""
Provide common persistence operations for a mapped model using a caller-owned async session.
The caller manages transaction commits and rollbacks.
"""
class BaseRepository[T: Base]:

    """
    Keep the async session and model used for repository operations.
    """
    def __init__(self, db: AsyncSession, model: type[T]) -> None:

        self.model = model
        self.db = db

    """
    Look up an entity by its UUID primary key. Return None if the row is absent.
    """
    async def find_by_id(self, entity_id: UUID) -> T | None:
        return await self.db.get(self.model, entity_id)

    """
    Save an entity to the session for persistence on flush.
    """
    def save(self, entity: T) -> None:
        self.db.add(entity)

    """
    Add multiple entities to the session for persistence on flush.
    """
    def save_all(self, entities: list[T]) -> None:
        self.db.add_all(entities)

    """
    Mark the entity for deletion on flush.
    """
    async def delete(self, entity: T) -> None:
        await self.db.delete(entity)
