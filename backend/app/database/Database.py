from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


class Database:

    def __init__(self, database_url: str) -> None:

        # Initialize the database engine and connection pool.
        self.engine = create_async_engine(database_url, pool_pre_ping=True)

        # Initialize the factory used to create database sessions.
        self.session_factory = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    """
    Release the database connection pool.
    """
    async def close(self) -> None:

        await self.engine.dispose()

    """
    Verify that the application can connect to PostgreSQL.
    """
    async def check_connection(self) -> None:

        async with self.engine.connect() as connection:

            await connection.execute(text("SELECT 1"))