import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp.types import INVALID_PARAMS, CallToolResult, ListToolsResult, TextContent


@pytest.fixture
def mcp_headers(agent_client: TestClient) -> dict[str, str]:
    headers = {"Accept": "application/json, text/event-stream", "Host": "localhost:8000"}
    response = agent_client.post("/mcp/", headers=headers, json={
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "ara-tests", "version": "1.0"},
        },
    })
    assert response.status_code == 200
    initialized = read_mcp_response(response.text)
    headers["MCP-Protocol-Version"] = initialized["result"]["protocolVersion"]
    headers["Mcp-Session-Id"] = response.headers["mcp-session-id"]
    notification = agent_client.post("/mcp/", headers=headers, json={
        "jsonrpc": "2.0", "method": "notifications/initialized",
    })
    assert notification.status_code == 202
    return headers


def read_mcp_response(body: str) -> dict[str, Any]:
    for line in body.splitlines():
        if line.startswith("data: "):
            message = json.loads(line[6:])
            if "result" in message or "error" in message:
                return message
    return json.loads(body)


def request_mcp(
    client: TestClient, headers: dict[str, str], method: str, **params: Any,
) -> dict[str, Any]:
    body = {"jsonrpc": "2.0", "id": 2, "method": method}
    if params:
        body["params"] = params
    response = client.post("/mcp/", headers=headers, json=body)
    assert response.status_code == 200
    return read_mcp_response(response.text)


def test_mcp_lists_native_tools_and_executes_calculator(
    agent_client: TestClient, mcp_headers: dict[str, str],
) -> None:
    listed = request_mcp(agent_client, mcp_headers, "tools/list")
    tools = ListToolsResult.model_validate(listed["result"]).tools
    assert {tool.name for tool in tools} == {
        "calculator", "web_search", "web_fetch", "document_generation",
    }
    calculator = next(tool for tool in tools if tool.name == "calculator")
    assert calculator.input_schema["properties"]["expression"]["type"] == "string"

    called = request_mcp(
        agent_client, mcp_headers, "tools/call",
        name="calculator", arguments={"expression": "2 + 2"},
    )
    result = CallToolResult.model_validate(called["result"])
    assert result.content == [TextContent(type="text", text="4.0")]
    assert result.is_error is False


@pytest.mark.parametrize(("arguments", "message"), [
    ({}, "Invalid tool arguments"),
    ({"expression": "1 / 0"}, "Tool execution failed"),
])
def test_mcp_maps_native_tool_failures_to_error_results(
    agent_client: TestClient, mcp_headers: dict[str, str],
    arguments: dict[str, str], message: str,
) -> None:
    called = request_mcp(
        agent_client, mcp_headers, "tools/call", name="calculator", arguments=arguments,
    )
    result = CallToolResult.model_validate(called["result"])
    assert result.is_error is True
    assert result.content == [TextContent(type="text", text=message)]


@pytest.mark.parametrize("name", ["unknown_tool", "github__lookup", "discover_mcp_tools"])
def test_mcp_rejects_tools_outside_the_native_registry(
    agent_client: TestClient, mcp_headers: dict[str, str], name: str,
) -> None:
    called = request_mcp(agent_client, mcp_headers, "tools/call", name=name, arguments={})
    assert called["error"]["code"] == INVALID_PARAMS
    assert "result" not in called
