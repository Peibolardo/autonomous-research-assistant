import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai.types.responses import Response, ResponseFunctionToolCall

from app.agents.Agent import Agent
from app.client.LLMClient import LLMClient
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.models.llms.LLMResponse import LLMResponse
from app.models.TokenUsage import TokenUsage


def calculator_call(call_id: str, expression: str) -> ResponseFunctionToolCall:
    return ResponseFunctionToolCall(
        id=f"fc_{call_id}",
        type="function_call",
        call_id=call_id,
        name="calculator",
        arguments=json.dumps({"expression": expression}),
    )


def test_agent_feeds_back_multiple_tools_and_recovers_on_a_later_iteration(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    calculator = app.state.tool_registry.get_tool("calculator")
    calculate = AsyncMock(side_effect=["3.0", ToolExecutionError("Division by zero"), "7.0"])
    monkeypatch.setattr(calculator, "execute", calculate)
    executor = app.state.tool_executor
    execute_tool = AsyncMock(wraps=executor.execute_tool)
    monkeypatch.setattr(executor, "execute_tool", execute_tool)

    first = calculator_call("first", "1 + 2")
    failed = calculator_call("failed", "1 / 0")
    dependent = calculator_call("dependent", "3.0 + 4")
    reasoning = completed_response.output[0]
    create_response.side_effect = [
        completed_response.model_copy(update={"output": [reasoning, first, failed]}),
        completed_response.model_copy(update={"output": [dependent]}),
        completed_response,
    ]

    response = agent_client.post("/agent/run", json={"message": "Calculate and recover."})

    assert response.status_code == 200
    payload = response.json()
    assert payload["content"] == "Test answer"
    assert payload["iterations"] == 3
    assert payload["tool_execution_count"] == {
        "successful_tools": 2,
        "failed_tools": 1,
        "rejected_tools": 0,
        "cancelled_tools": 0,
        "total_tools": 3,
    }
    assert [entry.args[0] for entry in execute_tool.await_args_list] == [
        ToolCall(call_id=item.call_id, name=item.name, arguments=item.arguments)
        for item in (first, failed, dependent)
    ]
    assert [entry.args[0].expression for entry in calculate.await_args_list] == [
        "1 + 2",
        "1 / 0",
        "3.0 + 4",
    ]
    assert create_response.await_count == 3

    second_input = create_response.await_args_list[1].kwargs["input"]
    third_input = create_response.await_args_list[2].kwargs["input"]
    assert second_input[2:4] == [
        item.model_dump(mode="json", exclude_unset=True) for item in (first, failed)
    ]
    assert third_input[6] == dependent.model_dump(mode="json", exclude_unset=True)

    for item, call_id, expected in [
        (second_input[4], "first", {"success": True, "output": "3.0", "error": None}),
        (
            second_input[5],
            "failed",
            {"success": False, "output": None, "error": "Tool execution failed"},
        ),
        (third_input[7], "dependent", {"success": True, "output": "7.0", "error": None}),
    ]:
        assert item["type"] == "function_call_output"
        assert item["call_id"] == call_id
        assert json.loads(item["output"]) == expected

    # The third request still includes the earlier tool calls and their results.
    assert third_input[2:6] == second_input[2:6]


def test_agent_reserves_the_last_model_turn_for_synthesis(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)

    async def successful_tool(call: ToolCall) -> ToolResult:
        return ToolResult(call_id=call.call_id, name=call.name, success=True, output="2.0")

    execute_tool = AsyncMock(side_effect=successful_tool)
    monkeypatch.setattr(app.state.tool_executor, "execute_tool", execute_tool)
    calls = [calculator_call(f"call_{number}", "1+1") for number in range(1, 3)]
    create_response.side_effect = [
        *(completed_response.model_copy(update={"output": [call]}) for call in calls),
        completed_response,
    ]

    response = agent_client.post("/agent/run", json={"message": "Run tools repeatedly."})

    assert response.status_code == 200
    assert response.json()["status"] == "partial"
    assert response.json()["termination_reason"] == "iteration_limit"
    assert response.json()["iterations"] == 3
    assert create_response.await_args_list[-1].kwargs["tools"] == []
    assert create_response.await_count == 3
    assert [entry.args[0].call_id for entry in execute_tool.await_args_list] == [
        call.call_id for call in calls
    ]
    assert "Agent reached its iteration limit of 2" in caplog.text


def test_reused_agent_isolates_runs_and_preserves_each_responses_usage(
    agent_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    client = Mock(spec=LLMClient)
    first_usage = TokenUsage(
        input_tokens=12, output_tokens=5, total_tokens=17, reasoning_tokens=2, cached_tokens=3
    )
    final_usage = TokenUsage(
        input_tokens=7, output_tokens=8, total_tokens=15, reasoning_tokens=4, cached_tokens=1
    )
    original_usage = (first_usage.model_copy(), final_usage.model_copy())
    final = LLMResponse(
        id="final",
        model="gpt-6-luna",
        status="completed",
        output_text="Final answer",
        output_items=[],
        usage=final_usage,
    )
    first_call = calculator_call("usage", "1+1")
    middle_call = calculator_call("no_usage", "2+2")
    first = final.model_copy(
        update={
            "usage": first_usage,
            "output_items": [first_call],
            "tool_calls": [
                ToolCall(
                    call_id=first_call.call_id,
                    name=first_call.name,
                    arguments=first_call.arguments,
                )
            ],
        }
    )
    middle = final.model_copy(
        update={
            "usage": None,
            "output_items": [middle_call],
            "tool_calls": [
                ToolCall(
                    call_id=middle_call.call_id,
                    name=middle_call.name,
                    arguments=middle_call.arguments,
                )
            ],
        }
    )
    client.generate.side_effect = [first, middle, final, final.model_copy(update={"usage": None})]

    async def successful_tool(call: ToolCall) -> ToolResult:
        return ToolResult(call_id=call.call_id, name=call.name, success=True, output="ok")

    monkeypatch.setattr(
        app.state.tool_executor, "execute_tool", AsyncMock(side_effect=successful_tool)
    )
    agent = Agent(
        llm_client=client,
        config=app.state.model_config,
        agent_config=app.state.agent_config,
        tool_registry=app.state.tool_registry,
        tool_executor=app.state.tool_executor,
    )

    result = asyncio.run(agent.run("First run"))
    next_result = asyncio.run(agent.run("Second run"))

    assert result.iterations == 3
    assert result.tool_execution_count is not None
    assert result.tool_execution_count.successful_tools == 2
    assert result.usage == TokenUsage(
        input_tokens=19, output_tokens=13, total_tokens=32, reasoning_tokens=6, cached_tokens=4
    )
    assert result.usage is not first.usage and result.usage is not final.usage
    assert (first.usage, final.usage) == original_usage
    assert middle.usage is None
    assert next_result.iterations == 1
    assert next_result.tool_execution_count is not None
    assert next_result.tool_execution_count.total_tools == 0
    assert next_result.usage is None
    next_request = client.generate.await_args_list[3].args[0]
    assert next_request.input == [{"role": "user", "content": "Second run"}]


def test_agent_blocks_equivalent_tool_call_and_warns_on_next_turn(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_identical_tool_calls", 1)
    monkeypatch.setattr(app.state.agent_config, "max_tool_calls", 1)
    first = calculator_call("first", "2+2")
    repeated = calculator_call("repeated", "2+2").model_copy(
        update={"arguments": '{"expression":"2+2"}'}
    )
    create_response.side_effect = [
        completed_response.model_copy(update={"output": [first, repeated]}),
        completed_response,
    ]

    response = agent_client.post("/agent/run", json={"message": "Calculate 2 + 2."})

    assert response.status_code == 200
    counts = response.json()["tool_execution_count"]
    assert counts["successful_tools"] == 1
    assert counts["rejected_tools"] == 1
    next_input = create_response.await_args_list[1].kwargs["input"]
    outputs = [item for item in next_input if item.get("type") == "function_call_output"]
    assert [item["call_id"] for item in outputs] == ["first", "repeated"]
    assert json.loads(outputs[0]["output"])["output"] == "4.0"
    blocked = json.loads(outputs[1]["output"])
    assert blocked["success"] is False
    assert blocked["output"] is None
    assert "repetition limit reached" in blocked["error"]
    assert {"role": "developer", "content": Agent.REPETITION_WARNING_PROMPT} in next_input
