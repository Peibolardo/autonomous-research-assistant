import asyncio

from anyio import CancelScope
from mcp.types import Tool
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.dto.mcp.MCPConnectionDTO import MCPConnectionTestDTO, MCPRemoteToolDTO
from app.dto.mcp.MCPExternalServerDTO import MCPServerDTO
from app.exceptions.custom_exceptions.MCPExceptions import (
    MCPConnectionError,
    MCPConnectionTimeoutError,
    MCPCredentialError,
    MCPManagementError,
    MCPServerNotFoundError,
)
from app.exceptions.custom_exceptions.PersistenceExceptions import PersistenceError
from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.infraestructure.CredentialEncryptionService import CredentialEncryptionService
from app.mcp.client.MCPClient import MCPClient
from app.mcp.client.MCPExternalServer import MCPExternalServer
from app.mcp.client.MCPServerRegistry import MCPServerRegistry
from app.repositories.MCPServerSettingsRepository import MCPServerSettingsRepository

"""
Manage persistent MCP settings and publish committed changes to the shared registry.
"""
class MCPManagementService:

    CONNECTION_TIMEOUT_SECONDS = 10.0

    """
    Reuse the application registry, client and lock across management requests.
    """
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        registry: MCPServerRegistry,
        client: MCPClient,
        encryption: CredentialEncryptionService,
        update_lock: asyncio.Lock,
    ) -> None:
        self.session_factory = session_factory
        self.registry = registry
        self.client = client
        self.encryption = encryption
        self.update_lock = update_lock

    """
    List the entire predefined catalog using credential-free status DTOs.
    """
    def list_servers(self) -> list[MCPServerDTO]:
        return [self._server_dto(server) for server in self.registry.get_all_servers()]

    """
    Enable or disable an existing integration.
    """
    async def update_enabled(self, name: str, enabled: bool) -> MCPServerDTO:
        return await self._update(self._find_server(name), enabled=enabled)

    """
    Encrypt a submitted token before it reaches the repository.
    """
    async def replace_credentials(self, name: str, token: SecretStr) -> MCPServerDTO:
        server = self._find_server(name)
        try:
            encrypted_token = self.encryption.encrypt(token)
        except MCPCredentialError:
            raise MCPManagementError("Unable to configure the MCP credential.") from None

        return await self._update(server, encrypted_token=encrypted_token)

    """
    Confirm connectivity by opening a session and listing tools.
    """
    async def test_connection(self, name: str) -> MCPConnectionTestDTO:
        await self._list_remote_tools(name)
        return MCPConnectionTestDTO(success=True)

    """
    Inspect the server's tools without adding them to an agent registry.
    """
    async def inspect_tools(self, name: str) -> list[MCPRemoteToolDTO]:
        tools = await self._list_remote_tools(name)
        return [
            MCPRemoteToolDTO(
                name=tool.name, description=tool.description, input_schema=tool.input_schema,
            )
            for tool in tools
        ]

    """
    Serialize settings changes and keep commit and registry publication together on cancellation.
    """
    async def _update(
        self, server: MCPExternalServer, *, enabled: bool | None = None,
        encrypted_token: str | None = None,
    ) -> MCPServerDTO:
        async with self.update_lock:
            # Once the write starts, finish it and publish the result before releasing the lock.
            with CancelScope(shield=True):
                update = asyncio.create_task(self._persist(server, enabled, encrypted_token))
                try:
                    await asyncio.shield(update)
                except asyncio.CancelledError:
                    while not update.done():
                        try:
                            await asyncio.shield(update)
                        except asyncio.CancelledError:
                            continue
                    update.result()
                    raise
            return update.result()

    """
    Apply the change against the latest database row and publish only after commit.
    """
    async def _persist(
        self, server: MCPExternalServer, enabled: bool | None, encrypted_token: str | None,
    ) -> MCPServerDTO:
        try:
            async with self.session_factory.begin() as db:
                settings = await MCPServerSettingsRepository(db).find_by_name(server.name)
                if settings is None:
                    raise PersistenceError("MCP server settings were not initialized.")

                if encrypted_token is not None:
                    # An initial credential activates authenticated integrations.
                    if server.requires_auth and settings.encrypted_token is None:
                        settings.enabled = True
                    settings.encrypted_token = encrypted_token
                elif enabled is not None:
                    if enabled and server.requires_auth and settings.encrypted_token is None:
                        raise MCPManagementError(
                            "Configure a credential before enabling this server.",
                        )
                    settings.enabled = enabled
        except SQLAlchemyError:
            raise PersistenceError("Unable to save MCP server settings.") from None

        self.registry.update_server(settings)
        return self._server_dto(self._find_server(server.name))

    """
    Bound remote discovery and translate expected provider failures to safe API errors.
    """
    async def _list_remote_tools(self, name: str) -> list[Tool]:
        server = self._find_server(name)
        if not server.is_available:
            raise MCPManagementError("The MCP integration is unavailable.")

        try:
            async with asyncio.timeout(self.CONNECTION_TIMEOUT_SECONDS):
                return await self.client.list_tools(server.name)
        except TimeoutError:
            raise MCPConnectionTimeoutError("The MCP connection timed out.") from None
        except ToolExecutionError:
            raise MCPConnectionError(
                "Unable to connect to the MCP server or list its tools.",
            ) from None

    """
    Resolve a predefined integration, even if it is currently disabled.
    """
    def _find_server(self, name: str) -> MCPExternalServer:
        server = self.registry.find_server(name)
        if server is None:
            raise MCPServerNotFoundError("MCP server not found.")
        return server

    """
    Expose the integration status and a credential presence flag only.
    """
    @staticmethod
    def _server_dto(server: MCPExternalServer) -> MCPServerDTO:
        return MCPServerDTO(
            name=server.name, description=server.description, url=server.url,
            enabled=server.enabled, requires_auth=server.requires_auth,
            has_credentials=server.encrypted_token is not None, available=server.is_available,
        )
