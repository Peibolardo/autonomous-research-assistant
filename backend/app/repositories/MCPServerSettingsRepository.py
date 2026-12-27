from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.MCPServerSettings import MCPServerSettings
from app.repositories.BaseRepository import BaseRepository

"""
Read persisted MCP server settings using the caller's database session.
"""
class MCPServerSettingsRepository(BaseRepository[MCPServerSettings]):

    """
    Bind the MCP settings model to the supplied database session.
    """
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, MCPServerSettings)

    """
    Load the settings that override the built-in server definitions at startup.
    """
    async def find_all(self) -> list[MCPServerSettings]:
        return list((await self.db.scalars(select(MCPServerSettings))).all())
