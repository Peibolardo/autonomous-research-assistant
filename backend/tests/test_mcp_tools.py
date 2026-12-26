import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient
from mcp.types import CallToolResult, ImageContent, TextContent, Tool
from openai.types.responses import Response, ResponseFunctionToolCall
from stream_support import done_payload

from app.dto.tools.ToolCall import ToolCall
from app.infraestructure.TokenEstimator import TokenEstimator
from app.mappers.ToolMappers import ToolMappers
from app.mcp.client.MCPClient import MCPClient
from app.mcp.client.MCPServerConfig import MCPServerConfig
from app.mcp.client.MCPServerRegistry import MCPServerRegistry
from app.tools.implementations.mcp_discovery.MCPDiscoveryMetadata import MCPDiscoveryMetadata
from app.tools.implementations.mcp_discovery.MCPDiscoveryTool import MCPDiscoveryTool
from app.tools.implementations.mcp_tool.MCPTool import MCPTool
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry

SCHEMA = {"type": "object", "properties": {"id": {"type": "integer"}}}


def test_mcp_discovery_metadata_is_private_and_registration_is_idempotent(
    tool_estimator: TokenEstimator, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MCP_TOKENS", raising=False)
    monkeypatch.delenv("MCP_TOKENS__GITHUB", raising=False)
    client = MCPClient(MCPServerRegistry(MCPServerConfig()))
    discovery = MCPDiscoveryTool(client)
    global_registry = ToolRegistry()
    global_registry.register_tool(discovery)
    description = discovery.get_definition()["description"]
    assert description and "ara (" in description
    assert "github (" not in description

    remote_tool = Tool(name="lookup", input_schema=SCHEMA, description="Look up a record")
    list_tools = AsyncMock(return_value=[remote_tool, Tool(name="details", input_schema=SCHEMA)])
    monkeypatch.setattr(client, "list_tools", list_tools)
    run_registry = global_registry.copy()
    executor = ToolExecutor(run_registry, tool_estimator)
    call = ToolCall(call_id="discover", name=discovery.name, arguments='{"server_name":" ARA "}')

    result = asyncio.run(executor.execute_tool(call, 4000))

    assert result.success and result.output
    assert json.loads(result.output)["tools_discovered"] == 2
    assert isinstance(result.metadata, MCPDiscoveryMetadata)
    assert result.metadata.server_name == "ara"
    assert result.metadata.tools[0] == remote_tool
    assert "metadata" not in result.model_dump()
    feedback = ToolMappers.map_tool_result(result)["output"]
    assert isinstance(feedback, str)
    assert "inputSchema" not in feedback
    assert "Look up a record" not in feedback

    run_registry.register_external_tools(result.metadata, client)
    original = run_registry.get_tool("ara__lookup")
    run_registry.register_external_tools(result.metadata, client)
    assert isinstance(original, MCPTool)
    assert run_registry.get_tool("ara__lookup") is original
    assert original.get_definition()["parameters"] == SCHEMA
    assert not original.get_definition()["strict"]
    assert set(run_registry.tools) == {discovery.name, "ara__lookup", "ara__details"}
    assert set(global_registry.tools) == {discovery.name}
    list_tools.assert_awaited_once_with("ara")


@pytest.mark.parametrize(("remote_result", "expected"), [
    (
        CallToolResult(
            content=[TextContent(type="text", text="fallback")],
            structured_content={"value": 42},
        ),
        '{"value": 42}',
    ),
    (
        CallToolResult(content=[
            TextContent(type="text", text="first"),
            ImageContent(type="image", data="AA==", mime_type="image/png"),
            TextContent(type="text", text="second"),
        ]),
        "first\nsecond",
    ),
    (CallToolResult(content=[]), ""),
    (CallToolResult(content=[], is_error=True), None),
    (
        CallToolResult(content=[ImageContent(type="image", data="AA==", mime_type="image/png")]),
        None,
    ),
])
def test_mcp_tool_normalizes_results_and_forwards_arguments(
    tool_estimator: TokenEstimator, remote_result: CallToolResult, expected: str | None,
) -> None:
    client = Mock(spec=MCPClient)
    client.call_tool = AsyncMock(return_value=remote_result)
    registry = ToolRegistry()
    registry.register_tool(MCPTool("ara", Tool(name="lookup", input_schema=SCHEMA), client))
    executor = ToolExecutor(registry, tool_estimator)
    call = ToolCall(call_id="remote", name="ara__lookup", arguments='{"id":42}')

    result = asyncio.run(executor.execute_tool(call, 4000))

    client.call_tool.assert_awaited_once_with("ara", "lookup", {"id": 42})
    if expected is None:
        assert not result.success and result.output is None
        assert result.error == "Tool execution failed"
    else:
        assert result.success and result.output
        assert json.loads(result.output) == {"content": expected}


@pytest.mark.parametrize("arguments", ["[1]", "{"])
def test_mcp_tool_rejects_non_object_or_invalid_json(
    tool_estimator: TokenEstimator, arguments: str,
) -> None:
    client = Mock(spec=MCPClient)
    client.call_tool = AsyncMock()
    registry = ToolRegistry()
    registry.register_tool(MCPTool("ara", Tool(name="lookup", input_schema=SCHEMA), client))

    result = asyncio.run(ToolExecutor(registry, tool_estimator).execute_tool(
        ToolCall(call_id="bad", name="ara__lookup", arguments=arguments), 4000,
    ))

    assert not result.success and result.error == "Invalid tool arguments"
    client.call_tool.assert_not_awaited()


def test_mcp_tool_output_is_truncated_to_budget(tool_estimator: TokenEstimator) -> None:
    client = Mock(spec=MCPClient)
    long_text = 'Quoted "text" and accented é. ' * 60
    client.call_tool = AsyncMock(return_value=CallToolResult(
        content=[TextContent(type="text", text=long_text)],
    ))
    registry = ToolRegistry()
    registry.register_tool(MCPTool("ara", Tool(name="lookup", input_schema=SCHEMA), client))
    executor = ToolExecutor(registry, tool_estimator)
    call = ToolCall(call_id="remote", name="ara__lookup", arguments="{}")

    result = asyncio.run(executor.execute_tool(call, 140))

    assert result.success and result.truncated and result.output
    assert tool_estimator.count_tokens(result.output) <= 140
    content = json.loads(result.output)["content"]
    assert 0 < len(content) < len(long_text)
    assert long_text.startswith(content)


def function_call(name: str, arguments: str, call_id: str) -> ResponseFunctionToolCall:
    return ResponseFunctionToolCall(
        type="function_call", name=name, arguments=arguments, call_id=call_id,
    )


@pytest.mark.parametrize("server_name", ["unknown-server", " ", "github"])
def test_agent_recovers_when_an_mcp_server_is_unavailable(
    agent_client: TestClient, create_response: AsyncMock, completed_response: Response,
    monkeypatch: pytest.MonkeyPatch, server_name: str,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    app.state.mcp_client.mcp_registry = MCPServerRegistry(MCPServerConfig(tokens={}))
    connect = Mock(side_effect=AssertionError("Unavailable servers must not be contacted"))
    monkeypatch.setattr(app.state.mcp_client, "_connect", connect)
    unknown = function_call(
        "discover_mcp_tools", json.dumps({"server_name": server_name}), "missing",
    )
    calculator = function_call("calculator", '{"expression":"2+2"}', "native")
    create_response.side_effect = [
        completed_response.model_copy(update={"output": [unknown, calculator]}),
        completed_response,
    ]

    response = agent_client.post("/agent/run", json={"message": "Try discovery and calculate."})

    done = done_payload(response)
    assert done["tool_execution_count"]["successful_tools"] == 1
    assert done["tool_execution_count"]["failed_tools"] == 1
    subsequent_input = create_response.await_args_list[1].kwargs["input"]
    outputs = {
        item["call_id"]: json.loads(item["output"])
        for item in subsequent_input if item.get("type") == "function_call_output"
    }
    connect.assert_not_called()
    assert outputs["missing"]["error"] == "Tool execution failed"
    assert outputs["native"]["output"] == "4.0"


def test_concurrent_agent_runs_discover_and_execute_independent_remote_tools(
    agent_client: TestClient, create_response: AsyncMock, completed_response: Response,
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    remote_secret = "phase14-fake-secret-in-error"
    monkeypatch.setenv("MCP_TOKENS__GITHUB", remote_secret)
    registry = MCPServerRegistry(MCPServerConfig())
    monkeypatch.setattr(app.state.mcp_client, "mcp_registry", registry)
    initial_definitions = app.state.tool_registry.get_definitions()
    both_discovering = asyncio.Event()
    discovered: set[str] = set()
    model_requests: dict[str, list[dict[str, object]]] = {"ara": [], "github": []}

    async def list_tools(server_name: str) -> list[Tool]:
        registry.get_servers(server_name)
        discovered.add(server_name)
        if len(discovered) == 2:
            both_discovering.set()
        await both_discovering.wait()
        return [Tool(name="lookup", input_schema=SCHEMA)]

    call_remote = AsyncMock(side_effect=[
        CallToolResult(
            content=[TextContent(type="text", text=remote_secret)], is_error=True,
        ),
        CallToolResult(
            content=[TextContent(type="text", text=remote_secret)], is_error=True,
        ),
    ])
    monkeypatch.setattr(app.state.mcp_client, "list_tools", list_tools)
    monkeypatch.setattr(app.state.mcp_client, "call_tool", call_remote)

    async def generate(**kwargs: object) -> Response:
        items = kwargs["input"]
        assert isinstance(items, list)
        request = items[0]["content"]
        requests = model_requests[request]
        requests.append(kwargs)
        if len(requests) == 1:
            calls = [function_call(
                "discover_mcp_tools", json.dumps({"server_name": request}), "discovery",
            )]
        elif len(requests) == 2:
            calls = [
                function_call(f"{request}__lookup", '{"id":42}', "remote"),
                function_call("calculator", '{"expression":"2+2"}', "native"),
            ]
        else:
            return completed_response
        return completed_response.model_copy(update={"output": calls})

    create_response.side_effect = generate

    async def run_concurrently() -> None:
        async with (
            asyncio.timeout(5),
            AsyncClient(transport=ASGITransport(app), base_url="http://testserver") as client,
        ):
            responses = await asyncio.gather(*(
                client.post("/agent/run", json={"message": request}) for request in model_requests
            ))
        for response in responses:
            done = done_payload(response)
            assert done["tool_execution_count"]["successful_tools"] == 2
            assert done["tool_execution_count"]["failed_tools"] == 1
            assert remote_secret not in response.text

    asyncio.run(run_concurrently())
    for name, requests in model_requests.items():
        assert len(requests) == 3
        assert requests[0]["tools"] == initial_definitions
        definitions = requests[1]["tools"]
        assert isinstance(definitions, list)
        assert [tool["name"] for tool in definitions if tool["name"].endswith("__lookup")] == [
            f"{name}__lookup",
        ]
        items = requests[2]["input"]
        assert isinstance(items, list)
        outputs = {
            item["call_id"]: json.loads(item["output"])
            for item in items if item.get("type") == "function_call_output"
        }
        assert outputs["remote"]["error"] == "Tool execution failed"
        assert outputs["native"]["output"] == "4.0"
    assert {entry.args[0] for entry in call_remote.await_args_list} == {"ara", "github"}
    assert all(entry.args[1:] == ("lookup", {"id": 42}) for entry in call_remote.await_args_list)
    assert app.state.tool_registry.get_definitions() == initial_definitions
    assert remote_secret not in repr(model_requests)
    assert remote_secret not in caplog.text
