import json
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai.types.responses import Response, ResponseFunctionToolCall
from stream_support import done_payload


def test_agent_returns_generated_response(
    agent_client: TestClient, create_response: AsyncMock, completed_response: Response
) -> None:
    create_response.return_value = completed_response

    response = agent_client.post("/agent/run", json={"message": "Summarize this."})

    assert response.status_code == 200
    payload = done_payload(response)
    wall_time = payload.pop("total_execution_time")
    timers = payload.pop("execution_times")
    assert wall_time > 0
    assert timers["tools_execution_time"] == 0
    assert all(value >= 0 for value in timers.values())
    assert sum(timers.values()) == pytest.approx(wall_time)
    assert payload == {
        "id": "resp_test",
        "model": "gpt-6-luna",
        "status": "completed",
        "llm_status": "completed",
        "termination_reason": "natural_completion",
        "content": "Test answer",
        "usage": {
            "input_tokens": 20,
            "output_tokens": 12,
            "total_tokens": 32,
            "reasoning_tokens": 4,
            "cached_tokens": 8,
        },
        "iterations": 1,
        "context_compressions": 0,
        "tool_calls_count": 0,
        "research_summary": None,
        "tool_execution_count": {
            "successful_tools": 0,
            "failed_tools": 0,
            "rejected_tools": 0,
            "cancelled_tools": 0,
            "total_tools": 0,
        },
        "incomplete_reason": None,
        "tool_executions": [],
    }
    app = agent_client.app
    assert isinstance(app, FastAPI)
    definitions = app.state.tool_registry.get_definitions()
    assert {definition["name"] for definition in definitions} == {
        "calculator",
        "document_generation",
        "discover_mcp_tools",
        "web_fetch",
        "web_search",
    }
    create_response.assert_awaited_once()
    request_items = create_response.await_args_list[0].kwargs["input"]
    assert request_items[0] == {"role": "user", "content": "Summarize this."}
    assert request_items[1]["role"] == "developer"
    assert "Research iteration: 1 of 2." in request_items[1]["content"]
    assert "Maximum tool calls permitted in this iteration: 5." in request_items[1]["content"]
    assert "standalone document" in request_items[1]["content"]
    assert "return it without generating an artifact." in request_items[1]["content"]

    create_response.assert_awaited_once_with(
        model="gpt-6-luna",
        instructions="Summarize the findings.",
        input=request_items,
        max_output_tokens=256,
        reasoning={"effort": "low"},
        tools=definitions,
        store=False,
        include=["reasoning.encrypted_content"],
        text={"format": {"type": "text"}},
    )


def test_agent_returns_tool_result_to_model(
    agent_client: TestClient, create_response: AsyncMock, completed_response: Response
) -> None:
    tool_call = ResponseFunctionToolCall(
        id="fc_calc",
        type="function_call",
        call_id="call_calc",
        name="calculator",
        arguments='{"expression":"2+2"}',
    )
    reasoning_item = completed_response.output[0]
    tool_response = completed_response.model_copy(update={"output": [reasoning_item, tool_call]})
    create_response.side_effect = [tool_response, completed_response]

    response = agent_client.post("/agent/run", json={"message": "Calculate 2 + 2."})

    assert response.status_code == 200
    payload = done_payload(response)
    assert payload["content"] == "Test answer"
    assert payload["iterations"] == 2
    assert payload["tool_execution_count"]["successful_tools"] == 1
    assert payload["execution_times"]["tools_execution_time"] > 0
    assert payload["usage"]["total_tokens"] == 64
    assert create_response.await_count == 2

    next_input = create_response.await_args_list[1].kwargs["input"]
    assert next_input[0] == {"role": "user", "content": "Calculate 2 + 2."}
    # Pydantic validates the SDK's iterable summary lazily.
    replayed_reasoning = next_input[1]
    assert replayed_reasoning | {"summary": list(replayed_reasoning["summary"])} == (
        reasoning_item.model_dump(exclude_unset=True)
    )
    assert next_input[2] == tool_call.model_dump(exclude_unset=True)
    assert next_input[3]["type"] == "function_call_output"
    assert next_input[3]["call_id"] == "call_calc"
    assert json.loads(next_input[3]["output"]) == {
        "success": True, "output": "4.0", "error": None, "truncated": False,
    }
