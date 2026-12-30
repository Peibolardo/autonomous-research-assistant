import asyncio
import logging
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import Field, ValidationError
from stream_support import execute_batch

from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.exceptions.custom_exceptions.ToolsExceptions import (
    ToolAlreadyRegisteredError,
    ToolExecutionError,
    ToolNotFoundError,
)
from app.infraestructure.TokenEstimator import TokenEstimator
from app.tools.base.BaseTool import BaseTool
from app.tools.base.ToolParameters import ToolParameters
from app.tools.implementations.calculator.CalculatorTool import CalculatorTool
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)
from app.tools.implementations.web_fetch.WebFetchTool import WebFetchTool
from app.tools.implementations.web_search.WebSearchTool import WebSearchTool
from app.tools.ToolBatchExecutor import ToolBatchExecutor
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry


class EchoParameters(ToolParameters):
    text: str
    repeat: int = Field(ge=1, le=3)


class EchoTool(BaseTool[EchoParameters]):
    name = "echo"
    description = "Repeat text"
    parameters = EchoParameters

    async def execute(self, arguments: EchoParameters) -> str:
        return arguments.text * arguments.repeat


class BatchParameters(ToolParameters):
    entries: list[EchoParameters]
    separator: str | None


class BatchTool(BaseTool[BatchParameters]):
    name = "batch"
    description = "Join repeated text"
    parameters = BatchParameters

    async def execute(self, arguments: BatchParameters) -> str:
        return (arguments.separator or "").join(
            entry.text * entry.repeat for entry in arguments.entries
        )


class MappingParameters(ToolParameters):
    entries: dict[str, int]


class MappingTool(BaseTool[MappingParameters]):
    name = "mapping"
    strict = False
    description = "Count entries"
    parameters = MappingParameters

    async def execute(self, arguments: MappingParameters) -> str:
        return str(len(arguments.entries))


class FailingTool(EchoTool):
    name = "failing"

    async def execute(self, arguments: EchoParameters) -> str:
        raise ToolExecutionError("internal detail: credential-value")


class BrokenTool(EchoTool):
    name = "broken"

    async def execute(self, arguments: EchoParameters) -> str:
        raise RuntimeError("implementation bug")


class InvalidModelTool(EchoTool):
    name = "invalid_model"

    async def execute(self, arguments: EchoParameters) -> str:
        EchoParameters.model_validate({})
        return ""


@pytest.fixture
def registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register_tool(EchoTool())
    return registry


def test_registration_and_duplicate_rejection(registry: ToolRegistry) -> None:
    echo = registry.get_tool("echo")
    batch = BatchTool()
    registry.register_tool(batch)
    assert registry.get_tool(batch.name) is batch

    with pytest.raises(ToolAlreadyRegisteredError):
        registry.register_tool(EchoTool())

    assert registry.get_tool(echo.name) is echo

    with pytest.raises(ToolNotFoundError, match="alias"):
        registry.get_tool("alias")


def test_registry_rejects_unknown_tool(registry: ToolRegistry) -> None:
    with pytest.raises(ToolNotFoundError, match="missing"):
        registry.get_tool("missing")


def test_generated_definitions(registry: ToolRegistry) -> None:
    batch = BatchTool()
    registry.register_tool(batch)
    definitions = registry.get_definitions()
    assert [definition["name"] for definition in definitions] == ["echo", "batch"]

    echo, batch_definition = definitions
    assert echo["type"] == "function"
    assert echo["name"] == "echo"
    assert echo["description"] == "Repeat text"
    assert echo["strict"] is True
    echo_schema = echo["parameters"]
    assert echo_schema is not None
    assert echo_schema["type"] == "object"
    assert echo_schema["required"] == ["text", "repeat"]
    assert echo_schema["additionalProperties"] is False
    echo_properties = echo_schema["properties"]
    assert isinstance(echo_properties, dict)
    assert echo_properties["repeat"]["minimum"] == 1
    assert echo_properties["repeat"]["maximum"] == 3

    batch_schema = batch_definition["parameters"]
    assert batch_schema is not None
    assert batch_schema["additionalProperties"] is False
    assert batch_schema["required"] == ["entries", "separator"]
    batch_properties = batch_schema["properties"]
    assert isinstance(batch_properties, dict)
    assert batch_properties["separator"]["anyOf"] == [
        {"type": "string"},
        {"type": "null"},
    ]
    assert "default" not in batch_properties["separator"]
    assert batch_properties["entries"]["items"] == {"$ref": "#/$defs/EchoParameters"}
    definitions_by_model = batch_schema["$defs"]
    assert isinstance(definitions_by_model, dict)
    nested = definitions_by_model["EchoParameters"]
    assert nested["additionalProperties"] is False
    assert nested["required"] == ["text", "repeat"]


def test_nonstrict_definition_keeps_local_validation(
    registry: ToolRegistry, tool_estimator: TokenEstimator
) -> None:
    class NonStrictEchoTool(EchoTool):
        name = "nonstrict_echo"
        strict = False

    tool = NonStrictEchoTool()
    registry.register_tool(tool)
    assert tool.get_definition()["strict"] is False
    call = ToolCall(call_id="call-nonstrict", name=tool.name, arguments='{"text":"x","repeat":"1"}')

    result = asyncio.run(ToolExecutor(registry, tool_estimator).execute_tool(call, 4000))

    assert result.error == "Invalid tool arguments"


def test_registration_rejects_open_object_schema(registry: ToolRegistry) -> None:
    tool = MappingTool()

    with pytest.raises(ValueError, match="additionalProperties must be false"):
        registry.register_tool(tool)

    with pytest.raises(ToolNotFoundError, match=tool.name):
        registry.get_tool(tool.name)

    with pytest.raises(ValidationError):
        tool.parameters.model_validate({"entries": {"example": "1"}})


def test_valid_execution(registry: ToolRegistry, tool_estimator: TokenEstimator) -> None:
    batch = BatchTool()
    registry.register_tool(batch)
    call = ToolCall(
        call_id="call-1",
        name=batch.name,
        arguments='{"entries":[{"text":"a","repeat":2},{"text":"b","repeat":1}],"separator":"-"}',
    )

    result = asyncio.run(ToolExecutor(registry, tool_estimator).execute_tool(call, 4000))

    assert result.execution_time is not None and result.execution_time >= 0
    assert result == ToolResult(
        call_id="call-1", name="batch", success=True, output="aa-b",
        original_output_tokens=tool_estimator.count_tokens("aa-b"),
        output_tokens=tool_estimator.count_tokens("aa-b"),
        execution_time=result.execution_time,
    )


@pytest.mark.parametrize(
    "arguments",
    [
        '{"text":',
        "[]",
        '{"text":"x"}',
        '{"text":"x","repeat":"2"}',
        '{"text":"x","repeat":0}',
        '{"text":"x","repeat":2,"extra":"private input"}',
    ],
)
def test_invalid_arguments(
    registry: ToolRegistry, arguments: str, tool_estimator: TokenEstimator
) -> None:
    call = ToolCall(call_id="call-2", name="echo", arguments=arguments)
    result = asyncio.run(ToolExecutor(registry, tool_estimator).execute_tool(call, 4000))

    assert result == ToolResult(
        call_id=call.call_id, name=call.name, success=False, error="Invalid tool arguments"
    )
    assert result.output is None


def test_unknown_tool_returns_unsuccessful_result(
    registry: ToolRegistry, tool_estimator: TokenEstimator
) -> None:
    call = ToolCall(call_id="call-3", name="missing", arguments="{}")
    result = asyncio.run(ToolExecutor(registry, tool_estimator).execute_tool(call, 4000))

    assert result == ToolResult(
        call_id=call.call_id, name=call.name, success=False, error="Tool is not registered"
    )
    assert result.output is None


def test_expected_execution_failure_hides_exception_details(
    registry: ToolRegistry, caplog: pytest.LogCaptureFixture, tool_estimator: TokenEstimator
) -> None:
    tool = FailingTool()
    registry.register_tool(tool)
    call = ToolCall(call_id="call-4", name=tool.name, arguments='{"text":"x","repeat":1}')
    with caplog.at_level(logging.WARNING):
        result = asyncio.run(ToolExecutor(registry, tool_estimator).execute_tool(call, 4000))

    assert result.execution_time is not None and result.execution_time >= 0
    assert result == ToolResult(
        call_id=call.call_id, name=call.name, success=False, error="Tool execution failed",
        execution_time=result.execution_time,
    )
    assert result.output is None
    assert "credential-value" not in caplog.text
    assert "ToolExecutionError" in caplog.text


@pytest.mark.parametrize(
    ("tool", "error"),
    [(BrokenTool(), RuntimeError), (InvalidModelTool(), ValidationError)],
)
def test_unexpected_errors_propagate(
    registry: ToolRegistry, tool: EchoTool, error: type[Exception], tool_estimator: TokenEstimator
) -> None:
    registry.register_tool(tool)
    call = ToolCall(call_id="call-5", name=tool.name, arguments='{"text":"x","repeat":1}')
    with pytest.raises(error):
        asyncio.run(ToolExecutor(registry, tool_estimator).execute_tool(call, 4000))


@pytest.mark.parametrize(
    ("success", "output", "error"),
    [
        (True, None, None),
        (True, "output", "error"),
        (True, b"output", None),
        (False, None, None),
        (False, "output", "error"),
    ],
)
def test_tool_result_rejects_invalid_outcomes(
    success: bool, output: object, error: str | None
) -> None:
    with pytest.raises(ValidationError):
        ToolResult.model_validate(
            {"call_id": "id", "name": "echo", "success": success, "output": output, "error": error}
        )


def test_lifespan_registers_tools(agent_client: TestClient, tavily_client: MagicMock) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    registry = app.state.tool_registry
    assert isinstance(registry, ToolRegistry)
    assert isinstance(app.state.tool_executor, ToolExecutor)
    assert isinstance(registry.get_tool("calculator"), CalculatorTool)
    assert isinstance(registry.get_tool("document_generation"), DocumentGeneratorTool)

    search = registry.get_tool("web_search")
    fetch = registry.get_tool("web_fetch")
    assert isinstance(search, WebSearchTool)
    assert isinstance(fetch, WebFetchTool)
    assert search.tavily_client is fetch.tavily_client is tavily_client


def test_builtin_function_schemas_use_openai_strict_mode(agent_client: TestClient) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    registry = app.state.tool_registry
    assert isinstance(registry, ToolRegistry)
    expected_properties = {
        "calculator": {"expression": "string"},
        "web_search": {"query": "string", "max_results": "integer"},
        "web_fetch": {"url": "string"},
        "document_generation": {"title": "string", "content": "string"},
        "discover_mcp_tools": {"server_name": "string"},
    }
    definitions = registry.get_definitions()
    assert {definition["name"] for definition in definitions} == expected_properties.keys()

    for definition in definitions:
        assert definition["type"] == "function"
        assert definition["strict"] is True
        schema = definition["parameters"]
        assert schema is not None
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        properties = expected_properties[definition["name"]]
        required = schema["required"]
        actual_properties = schema["properties"]
        assert isinstance(required, list)
        assert isinstance(actual_properties, dict)
        assert set(required) == properties.keys()
        assert {name: field["type"] for name, field in actual_properties.items()} == properties


def test_tool_batch_limits_concurrency_and_preserves_order(
    registry: ToolRegistry, monkeypatch: pytest.MonkeyPatch, tool_estimator: TokenEstimator
) -> None:
    class ConcurrentEchoTool(EchoTool):
        name = "concurrent_echo"
        supports_concurrency = True

    registry.register_tool(ConcurrentEchoTool())
    executor = ToolExecutor(registry, tool_estimator)
    batch_executor = ToolBatchExecutor(executor)

    async def run_batch() -> None:
        running: set[str] = set()
        completed: list[str] = []
        first_can_finish = asyncio.Event()
        peak_concurrency = 0

        async def execute(call: ToolCall, _max_tool_output_tokens: int) -> ToolResult:
            nonlocal peak_concurrency
            if call.call_id == "serial":
                assert not running
                assert len(completed) == 3
            if call.call_id == "after":
                assert "serial" in completed

            running.add(call.call_id)
            peak_concurrency = max(peak_concurrency, len(running))
            if call.call_id == "first":
                await first_can_finish.wait()
            elif call.call_id == "second":
                await asyncio.sleep(0)
                first_can_finish.set()
            running.remove(call.call_id)
            completed.append(call.call_id)
            return ToolResult(call_id=call.call_id, name=call.name, success=True, output="ok")

        monkeypatch.setattr(executor, "execute_tool", execute)
        calls = [
            ToolCall(
                call_id=call_id,
                name="echo" if call_id == "serial" else "concurrent_echo",
                arguments='{"text":"x","repeat":1}',
            )
            for call_id in ("first", "second", "third", "serial", "after")
        ]

        results = await asyncio.wait_for(execute_batch(batch_executor, calls, 2), timeout=2)

        assert peak_concurrency == 2
        assert completed[0] == "second"
        assert [result.call_id for result in results] == [call.call_id for call in calls]

    asyncio.run(run_batch())
