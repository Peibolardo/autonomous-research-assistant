from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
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

    """
    Read one settings row using the server name as its primary key.
    """
    async def find_by_name(self, server_name: str) -> MCPServerSettings | None:
        return await self.db.get(MCPServerSettings, server_name)

    """
    Insert missing catalog rows without overwriting existing credentials or flags.
    """
    async def initialize_defaults(self, defaults: dict[str, bool]) -> None:
        statement = insert(MCPServerSettings).values([
            {"server_name": name, "enabled": enabled} for name, enabled in defaults.items()
        ])
        await self.db.execute(statement.on_conflict_do_nothing(
            index_elements=[MCPServerSettings.server_name],
        ))
