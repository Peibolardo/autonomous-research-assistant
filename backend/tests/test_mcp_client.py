import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock, Mock, call

import pytest
from cryptography.fernet import Fernet
from httpx2 import (
    ASGITransport,
    AsyncClient,
    ConnectError,
    MockTransport,
    ReadTimeout,
    Request,
    Timeout,
)
from httpx2 import Response as HTTPResponse
from mcp import MCPError
from mcp.server import Server, ServerRequestContext
from mcp.types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
)
from pydantic import SecretStr
from starlette.types import Receive, Scope, Send

from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.infraestructure.CredentialEncryptionService import CredentialEncryptionService
from app.mcp.client.MCPClient import MCPClient
from app.mcp.client.MCPServerRegistry import MCPServerRegistry
from app.models.MCPServerSettings import MCPServerSettings


@pytest.fixture
def mcp_registry() -> MCPServerRegistry:
    return MCPServerRegistry([])


@pytest.fixture
def encryption() -> CredentialEncryptionService:
    return CredentialEncryptionService(SecretStr(Fernet.generate_key().decode()))


@pytest.mark.parametrize("enabled", [False, True])
def test_registry_loads_encrypted_settings_and_filters_available_servers(
    mcp_registry: MCPServerRegistry, encryption: CredentialEncryptionService, enabled: bool,
) -> None:
    assert {server.name for server in mcp_registry.get_mcp_registry_servers()} == {"ara"}
    assert mcp_registry.get_servers(" ARA ").encrypted_token is None

    token = "phase14-fake-settings-token"
    encrypted_token = encryption.encrypt(SecretStr(token))
    registry = MCPServerRegistry([MCPServerSettings(
        server_name="github", enabled=enabled, encrypted_token=encrypted_token,
    )])
    assert {server.name for server in registry.get_mcp_registry_servers()} == (
        {"ara", "github"} if enabled else {"ara"}
    )
    github = next(server for server in registry.get_all_servers() if server.name == "github")
    assert github.requires_auth
    assert github.encrypted_token == SecretStr(encrypted_token)
    assert token not in repr(github)
    assert token not in github.model_dump_json()
    assert {server.name for server in mcp_registry.get_mcp_registry_servers()} == {"ara"}
    if enabled:
        assert registry.get_servers(" GitHub ") is github
    else:
        with pytest.raises(ToolExecutionError, match="unavailable"):
            registry.get_servers("github")


@pytest.mark.parametrize("server_name", ["ara", "github"])
def test_mcp_client_paginates_and_calls_a_local_server_with_owned_connections(
    mcp_registry: MCPServerRegistry, monkeypatch: pytest.MonkeyPatch, server_name: str,
    encryption: CredentialEncryptionService,
) -> None:
    cursors: list[str | None] = []
    calls: list[CallToolRequestParams] = []
    clients: list[AsyncClient] = []

    async def list_tools(
        _context: ServerRequestContext[object], params: PaginatedRequestParams | None,
    ) -> ListToolsResult:
        cursor = params.cursor if params else None
        cursors.append(cursor)
        name = "first" if cursor is None else "second"
        return ListToolsResult(
            tools=[Tool(name=name, input_schema={"type": "object"})],
            next_cursor="page-2" if cursor is None else None,
        )

    async def call_tool(
        _context: ServerRequestContext[object], params: CallToolRequestParams,
    ) -> CallToolResult:
        calls.append(params)
        return CallToolResult(content=[TextContent(type="text", text="local result")])

    server: Server[object] = Server(
        "test-external", on_list_tools=list_tools, on_call_tool=call_tool,
    )
    asgi_app = server.streamable_http_app(json_response=True, stateless_http=True)
    token = "phase14-fake-local-token" if server_name == "github" else None
    if token is not None:
        mcp_registry = MCPServerRegistry([MCPServerSettings(
            server_name="github", enabled=True, encrypted_token=encryption.encrypt(SecretStr(token)),
        )])
    mcp_registry.get_servers(server_name).url = "http://localhost:8000/mcp"

    async def local_server(scope: Scope, receive: Receive, send: Send) -> None:
        expected = f"Bearer {token}".encode() if token is not None else None
        assert dict(scope["headers"]).get(b"authorization") == expected
        await asgi_app(scope, receive, send)

    def open_http_client(*, headers: dict[str, str], timeout: Timeout) -> AsyncClient:
        client = AsyncClient(
            transport=ASGITransport(local_server), headers=headers, timeout=timeout,
        )
        clients.append(client)
        return client

    monkeypatch.setattr("app.mcp.client.MCPClient.httpx2.AsyncClient", open_http_client)
    client = MCPClient(mcp_registry, encryption)

    async def verify() -> None:
        async with asyncio.timeout(5), server.session_manager.run():
            tools = await client.list_tools(f" {server_name.upper()} ")
            assert [tool.name for tool in tools] == ["first", "second"]
            result = await client.call_tool(server_name, "second", {"argument": 42})
            assert result.content == [TextContent(type="text", text="local result")]

    asyncio.run(verify())
    assert cursors[:2] == [None, "page-2"]
    assert [(entry.name, entry.arguments) for entry in calls] == [("second", {"argument": 42})]
    assert len(clients) == 2 and all(client.is_closed for client in clients)


@pytest.mark.parametrize("failure", ["unauthorized", "network", "timeout"])
def test_mcp_transport_failures_are_safe_and_release_the_http_client(
    encryption: CredentialEncryptionService, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture, failure: str,
) -> None:
    token = "phase14-fake-transport-token"
    registry = MCPServerRegistry([MCPServerSettings(
        server_name="github", enabled=True, encrypted_token=encryption.encrypt(SecretStr(token)),
    )])
    client = MCPClient(registry, encryption)
    requests: list[Request] = []
    clients: list[AsyncClient] = []

    async def transport(request: Request) -> HTTPResponse:
        requests.append(request)
        if failure == "network":
            raise ConnectError(token, request=request)
        if failure == "timeout":
            raise ReadTimeout(token, request=request)
        return HTTPResponse(401, text=token)

    def open_http_client(*, headers: dict[str, str], timeout: Timeout) -> AsyncClient:
        result = AsyncClient(transport=MockTransport(transport), headers=headers, timeout=timeout)
        clients.append(result)
        return result

    monkeypatch.setattr("app.mcp.client.MCPClient.httpx2.AsyncClient", open_http_client)
    with pytest.raises(ToolExecutionError) as error:
        asyncio.run(client.list_tools("github"))

    assert requests
    assert {request.headers["Authorization"] for request in requests} == {f"Bearer {token}"}
    assert len(clients) == 1 and clients[0].is_closed
    assert token not in str(error.value)
    assert token not in caplog.text


@pytest.mark.parametrize("unexpected", [False, True])
def test_mcp_nested_errors_translate_only_expected_failures(
    mcp_registry: MCPServerRegistry, monkeypatch: pytest.MonkeyPatch, unexpected: bool,
    encryption: CredentialEncryptionService,
) -> None:
    failure = MCPError(INVALID_PARAMS, "remote MCP failure")
    nested: ExceptionGroup[Exception] = ExceptionGroup(
        "transport", [ExceptionGroup("client", [failure, OSError("network error")])],
    )
    if unexpected:
        nested = ExceptionGroup("mixed", [nested, RuntimeError("programming error")])

    sdk = MagicMock()
    sdk.call_tool = AsyncMock(side_effect=nested)
    sdk.__aenter__.return_value = sdk
    http = MagicMock()
    http.__aenter__.return_value = http
    monkeypatch.setattr("app.mcp.client.MCPClient.Client", Mock(return_value=sdk))
    monkeypatch.setattr("app.mcp.client.MCPClient.httpx2.AsyncClient", Mock(return_value=http))
    client = MCPClient(mcp_registry, encryption)

    if unexpected:
        with pytest.raises(ExceptionGroup) as error:
            asyncio.run(client.call_tool("ara", "test", {}))
        assert error.value.subgroup(RuntimeError) is not None
        assert error.value.subgroup(ToolExecutionError) is not None
    else:
        with pytest.raises(ToolExecutionError):
            asyncio.run(client.call_tool("ara", "test", {}))

    assert sdk.call_tool.await_args_list == [call("test", {})]
    sdk.__aexit__.assert_awaited_once()
    http.__aexit__.assert_awaited_once()


@pytest.mark.parametrize(
    "operation",
    [
        pytest.param(
            "discover",
            marks=pytest.mark.xfail(
                reason="MCP discovery payload credential scanning deferred.",
                strict=True,
            ),
        ),
        pytest.param(
            "execute",
            marks=pytest.mark.xfail(
                reason="MCP execution payload credential scanning deferred.",
                strict=True,
            ),
        ),
        "error",
        "invalid-ciphertext",
    ],
)
def test_authenticated_mcp_payloads_cannot_expose_credentials(
    encryption: CredentialEncryptionService, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture, operation: str,
) -> None:
    token = "fake-token-for-payload-tests"
    ciphertext = encryption.encrypt(SecretStr(token))
    registry = MCPServerRegistry([MCPServerSettings(
        server_name="github", enabled=True,
        encrypted_token="invalid-stored-value" if operation == "invalid-ciphertext" else ciphertext,
    )])
    client = MCPClient(registry, encryption)
    sdk = MagicMock()
    sdk.__aenter__.return_value = sdk
    http_factory = Mock(return_value=MagicMock())
    monkeypatch.setattr("app.mcp.client.MCPClient.Client", Mock(return_value=sdk))
    monkeypatch.setattr("app.mcp.client.MCPClient.httpx2.AsyncClient", http_factory)

    async def list_tools(**_kwargs: object) -> ListToolsResult:
        logging.getLogger("mcp.client.streamable_http").warning("Provider payload: %s", token)
        return ListToolsResult(tools=[Tool(
            name="lookup", description=ciphertext, input_schema={"type": "object"},
        )])

    async def call_tool(*_args: object) -> CallToolResult:
        return CallToolResult(
            content=[TextContent(type="text", text=token)], is_error=operation == "error",
        )

    sdk.list_tools.side_effect = list_tools
    sdk.call_tool.side_effect = call_tool
    if operation == "error":
        result = asyncio.run(client.call_tool("github", "lookup", {}))
        assert result.is_error and result.content == []
    else:
        with pytest.raises(ToolExecutionError) as error:
            if operation == "execute":
                asyncio.run(client.call_tool("github", "lookup", {}))
            else:
                asyncio.run(client.list_tools("github"))
        assert token not in str(error.value)
        assert ciphertext not in str(error.value)

    if operation == "invalid-ciphertext":
        http_factory.assert_not_called()
    assert token not in caplog.text
    assert ciphertext not in caplog.text
