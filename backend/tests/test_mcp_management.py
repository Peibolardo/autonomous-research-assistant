import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
import tiktoken
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient
from mcp.types import Tool
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError
from test_session_deletion import database_scope

from app.core import lifespan
from app.dto.mcp.MCPServerUpdateDTO import MCPCredentialUpdate
from app.exceptions.custom_exceptions.MCPExceptions import MCPCredentialError
from app.exceptions.custom_exceptions.PersistenceExceptions import PersistenceError
from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.infraestructure.CredentialEncryptionService import CredentialEncryptionService
from app.main import app
from app.mcp.client.MCPClient import MCPClient
from app.mcp.client.MCPServerRegistry import MCPServerRegistry
from app.models.MCPServerSettings import MCPServerSettings
from app.services.MCPManagementService import MCPManagementService
from app.tools.implementations.mcp_tool.MCPTool import MCPTool


def test_encryption_rejects_malformed_keys_and_tokens_without_exposing_values() -> None:
    encryption = CredentialEncryptionService(SecretStr(Fernet.generate_key().decode()))
    original = SecretStr("fake-original-token")
    encrypted = encryption.encrypt(original)
    assert original.get_secret_value() not in encrypted
    assert encryption.decrypt(encrypted) == original

    wrong_key = CredentialEncryptionService(SecretStr(Fernet.generate_key().decode()))
    with pytest.raises(MCPCredentialError, match="Unable to decrypt"):
        wrong_key.decrypt(encrypted)

    with pytest.raises(MCPCredentialError) as malformed:
        encryption.decrypt("fake-corrupted-token")
    assert "fake-corrupted-token" not in str(malformed.value)

    with pytest.raises(MCPCredentialError, match="valid Fernet key") as bad_key:
        CredentialEncryptionService(SecretStr("fake-malformed-key"))
    assert "fake-malformed-key" not in str(bad_key.value)


def test_startup_requires_a_valid_key_before_opening_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def verify() -> None:
        create_db = Mock()
        sdk = Mock()
        monkeypatch.setattr(lifespan, "Database", create_db)
        monkeypatch.setattr(lifespan, "OpenAISettings", sdk)
        monkeypatch.setattr(lifespan, "TavilySettings", sdk)
        monkeypatch.setattr(lifespan, "Settings", lambda: SimpleNamespace(mcp_encryption_key=None))
        with pytest.raises(RuntimeError, match="MCP_ENCRYPTION_KEY must be configured"):
            async with lifespan.lifespan(app):
                pytest.fail("Missing key must prevent startup.")

        monkeypatch.setattr(
            lifespan,
            "Settings",
            lambda: SimpleNamespace(mcp_encryption_key=SecretStr("fake-invalid-key")),
        )
        with pytest.raises(MCPCredentialError, match="valid Fernet key"):
            async with lifespan.lifespan(app):
                pytest.fail("Malformed key must prevent startup.")
        create_db.assert_not_called()

    asyncio.run(verify())


def test_management_api_persists_credentials_and_restores_settings_on_restart(
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
    tokenizer_encoding: tiktoken.Encoding,
) -> None:
    async def verify() -> None:
        async with database_scope(postgres_url) as factory:
            key = Fernet.generate_key().decode()
            monkeypatch.setenv("MCP_ENCRYPTION_KEY", key)
            monkeypatch.setenv("DATABASE_URL", postgres_url)
            monkeypatch.setenv("SYSTEM_PROMPT", "Test prompt.")
            monkeypatch.setattr(lifespan, "OpenAISettings", Mock())
            monkeypatch.setattr(lifespan, "TavilySettings", Mock())
            monkeypatch.setattr(lifespan, "AsyncOpenAI", MagicMock())
            monkeypatch.setattr(lifespan, "AsyncTavilyClient", MagicMock())
            discover = AsyncMock(side_effect=AssertionError("Startup must not probe MCP servers."))
            monkeypatch.setattr(MCPClient, "list_tools", discover)
            database = SimpleNamespace(
                session_factory=factory,
                check_connection=AsyncMock(),
                close=AsyncMock(),
            )
            monkeypatch.setattr(lifespan, "Database", lambda _url: database)

            token, replacement = "fake-initial-github-token", "fake-replacement-github-token"
            async with factory.begin() as db:
                db.add(
                    MCPServerSettings(
                        server_name="obsolete",
                        enabled=True,
                        encrypted_token="legacy-value",
                    )
                )

            async with lifespan.lifespan(app):
                async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as api:
                    listed = await api.get("/mcp-servers")
                    assert listed.status_code == 200
                    servers = {row["name"]: row for row in listed.json()}
                    assert set(servers) == {"ara", "github"}
                    assert servers["ara"]["available"] is True
                    assert servers["github"]["enabled"] is False
                    assert servers["github"]["has_credentials"] is False
                    async with factory() as db:
                        assert await db.get(MCPServerSettings, "ara") is not None
                        assert await db.get(MCPServerSettings, "github") is not None

                    assert (
                        await api.patch("/mcp-servers/github", json={"enabled": True})
                    ).status_code == 422
                    assert (
                        await api.patch("/mcp-servers/missing", json={"enabled": False})
                    ).status_code == 404
                    invalid = await api.put(
                        "/mcp-servers/github/credentials",
                        json={"token": {"unexpected": token}},
                    )
                    assert invalid.status_code == 422 and token not in invalid.text
                    invalid = await api.patch("/mcp-servers/ara", json={"enabled": "false"})
                    assert invalid.status_code == 422
                    invalid = await api.patch(
                        "/mcp-servers/ara",
                        json={"enabled": True, "url": "https://example.test"},
                    )
                    assert invalid.status_code == 422

                    configured = await api.put(
                        "/mcp-servers/GitHub/credentials", json={"token": token}
                    )
                    assert configured.status_code == 200
                    assert configured.json()["enabled"] is True
                    assert configured.json()["has_credentials"] is True
                    assert configured.json()["available"] is True
                    assert token not in configured.text and key not in configured.text
                    assert "encrypted_token" not in configured.json()
                    active = app.state.mcp_registry.get_servers("github")
                    assert active.encrypted_token.get_secret_value() != token
                    assert (
                        await api.patch("/mcp-servers/github", json={"enabled": False})
                    ).status_code == 200
                    replaced = await api.put(
                        "/mcp-servers/github/credentials",
                        json={"token": replacement},
                    )
                    assert replaced.status_code == 200 and replaced.json()["enabled"] is False
                    assert replacement not in replaced.text
                    assert (await api.post("/mcp-servers/github/test")).status_code == 422
                    enabled = await api.patch("/mcp-servers/github", json={"enabled": True})
                    assert enabled.status_code == 200 and enabled.json()["available"] is True
                    disabled = await api.patch("/mcp-servers/github", json={"enabled": False})
                    assert disabled.status_code == 200

                    async with factory() as db:
                        row = await db.get(MCPServerSettings, "github")
                        assert row and row.encrypted_token and not row.enabled
                        encrypted_token = row.encrypted_token
                        assert replacement not in encrypted_token
                        assert (
                            app.state.credential_encryption_service.decrypt(
                                encrypted_token,
                            ).get_secret_value()
                            == replacement
                        )
                        before_restart = row.updated_at

            async with lifespan.lifespan(app):
                restored = app.state.mcp_registry.find_server("github")
                assert not restored.enabled and not restored.is_available
                assert restored.encrypted_token.get_secret_value() == encrypted_token
                async with factory() as db:
                    row = await db.get(MCPServerSettings, "github")
                    assert row and row.updated_at == before_restart
                    assert row.encrypted_token == encrypted_token
                assert {server.name for server in app.state.mcp_registry.get_all_servers()} == {
                    "github",
                    "ara",
                }
                discover.assert_not_awaited()

    asyncio.run(verify())


@pytest.mark.parametrize(
    ("case", "status_code"),
    [("success", 200), ("failure", 502), ("timeout", 504)],
)
def test_connectivity_and_tool_inspection_use_discovery_only(
    agent_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    status_code: int,
) -> None:
    source = app.state.mcp_client
    registry = app.state.tool_registry
    calls = AsyncMock()
    monkeypatch.setattr(source, "call_tool", calls)
    safe_tool = Tool(name="lookup", input_schema={"type": "object"})

    async def wait_forever(_server: str) -> list[Tool]:
        await asyncio.Event().wait()
        return []

    discovery = AsyncMock(return_value=[safe_tool])
    if case == "failure":
        discovery.side_effect = ToolExecutionError("fake-secret-in-provider-error")
    elif case == "timeout":
        discovery.side_effect = wait_forever
        monkeypatch.setattr(MCPManagementService, "CONNECTION_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(source, "list_tools", discovery)

    tested = agent_client.post("/mcp-servers/ara/test")
    inspected = agent_client.get("/mcp-servers/ara/tools")
    assert tested.status_code == status_code
    assert inspected.status_code == status_code
    assert "fake-secret-in-provider-error" not in tested.text + inspected.text
    if case == "success":
        assert tested.json() == {"success": True}
        assert inspected.json() == [
            {"name": "lookup", "description": None, "input_schema": {"type": "object"}},
        ]
    assert "ara__lookup" not in registry.tools
    calls.assert_not_awaited()
    assert discovery.await_count == 2

    assert agent_client.post("/mcp-servers/github/test").status_code == 422
    assert agent_client.get("/mcp-servers/unknown/tools").status_code == 404
    assert discovery.await_count == 2


def test_disabling_a_server_blocks_previously_discovered_tools_before_connecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = MCPServerRegistry([])
    encryption = CredentialEncryptionService(SecretStr(Fernet.generate_key().decode()))
    client = MCPClient(registry, encryption)
    remote = MCPTool("ara", Tool(name="lookup", input_schema={"type": "object"}), client)
    registry.update_server(MCPServerSettings(server_name="ara", enabled=False))
    open_connection = Mock()
    monkeypatch.setattr(client, "_connect", open_connection)
    with pytest.raises(ToolExecutionError, match="unavailable"):
        asyncio.run(remote.execute(remote.validate_arguments("{}")))
    with pytest.raises(ToolExecutionError, match="unavailable"):
        asyncio.run(client.list_tools("ara"))
    open_connection.assert_not_called()


def test_failed_settings_commit_keeps_the_runtime_registry_unchanged() -> None:
    async def verify() -> None:
        registry = MCPServerRegistry([])
        encryption = CredentialEncryptionService(SecretStr(Fernet.generate_key().decode()))
        client = MCPClient(registry, encryption)
        pending = MCPServerSettings(server_name="ara", enabled=True)
        db = SimpleNamespace(get=AsyncMock(return_value=pending))

        @asynccontextmanager
        async def rollback() -> AsyncIterator[SimpleNamespace]:
            yield db
            raise SQLAlchemyError("fake-secret-in-database-error")

        service = MCPManagementService(
            Mock(begin=rollback),
            registry,
            client,
            encryption,
            asyncio.Lock(),
        )
        original = registry.get_servers("ara")
        with pytest.raises(PersistenceError, match="Unable to save MCP server settings") as error:
            await service.update_enabled("ara", False)
        assert not pending.enabled
        assert registry.get_servers("ara") is original
        assert "fake-secret-in-database-error" not in str(error.value)

    asyncio.run(verify())


def test_cancelled_update_finishes_commit_before_next_update(
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def verify() -> None:
        async with database_scope(postgres_url) as factory:
            settings = MCPServerSettings(server_name="github", enabled=False)
            async with factory.begin() as db:
                db.add(settings)

            registry = MCPServerRegistry([settings])
            encryption = CredentialEncryptionService(SecretStr(Fernet.generate_key().decode()))
            service = MCPManagementService(
                factory,
                registry,
                MCPClient(registry, encryption),
                encryption,
                asyncio.Lock(),
            )
            committing, finish_commit, second_started = (
                asyncio.Event(),
                asyncio.Event(),
                asyncio.Event(),
            )

            @asynccontextmanager
            async def block_first_commit() -> AsyncIterator[object]:
                async with factory.begin() as db:
                    yield db
                    if not committing.is_set():
                        committing.set()
                        await finish_commit.wait()

            monkeypatch.setattr(service, "session_factory", Mock(begin=block_first_commit))
            token = MCPCredentialUpdate(token=SecretStr("fake-concurrent-token")).token

            async def disable() -> None:
                second_started.set()
                await service.update_enabled("github", False)

            async with asyncio.timeout(5):
                setting = asyncio.create_task(service.replace_credentials("github", token))
                await committing.wait()
                assert [server.name for server in registry.get_mcp_registry_servers()] == ["ara"]
                setting.cancel()
                disabling = asyncio.create_task(disable())
                await second_started.wait()
                setting.cancel()
                assert not disabling.done()
                finish_commit.set()
                with pytest.raises(asyncio.CancelledError):
                    await setting
                await disabling

            async with factory() as db:
                row = await db.get(MCPServerSettings, "github")
                assert row and row.encrypted_token and not row.enabled
                runtime = registry.find_server("github")
                assert runtime and runtime.encrypted_token == SecretStr(row.encrypted_token)
                assert not runtime.is_available
                assert encryption.decrypt(row.encrypted_token) == token

    asyncio.run(verify())
