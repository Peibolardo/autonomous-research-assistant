import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai.types.responses import Response, ResponseFunctionToolCall
from stream_support import done_payload, error_payload, stream_events, synthesis_response

from app.agents.Agent import Agent
from app.core.dependencies import get_agent_execution_service
from app.dto.llms.SynthesisResult import SynthesisResult
from app.dto.tools.ToolResult import ToolResult
from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.infraestructure.TokenEstimator import TokenEstimator
from app.tools.implementations.document_generator.DocumentGeneratorTool import DocumentGeneratorTool
from app.tools.ToolUtils import ToolUtils


def test_iteration_and_global_tool_limits_preserve_call_ids(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_iterations", 4)
    monkeypatch.setattr(app.state.agent_config, "max_tool_calls", 3)
    monkeypatch.setattr(app.state.agent_config, "max_tool_calls_per_iteration", 2)
    calls = [
        ResponseFunctionToolCall(
            type="function_call", call_id=f"call-{index}", name="calculator",
            arguments=json.dumps({"expression": str(index)}),
        )
        for index in range(6)
    ]
    create_response.side_effect = [
        completed_response.model_copy(update={"output": calls[:3]}),
        completed_response.model_copy(update={"output": calls[3:]}),
        synthesis_response(completed_response),
    ]

    response = agent_client.post("/agent/run", json={"message": "Run the calculations."})

    payload = done_payload(response)
    assert payload["termination_reason"] == "tool_call_limit"
    assert payload["tool_execution_count"] == {
        "successful_tools": 3, "failed_tools": 0, "rejected_tools": 3,
        "cancelled_tools": 0, "total_tools": 6,
    }
    assert payload["tool_calls_count"] == 3
    assert create_response.await_count == 3
    for request_index, available, remaining in [(0, 2, 3), (1, 1, 1)]:
        instructions = create_response.await_args_list[request_index].kwargs["input"][-1]
        assert instructions["role"] == "developer"
        assert f"Remaining tool calls: {remaining}." in instructions["content"]
        iteration_limit = f"Maximum tool calls permitted in this iteration: {available}."
        assert iteration_limit in instructions["content"]
    synthesis = create_response.await_args_list[2].kwargs
    assert synthesis["tools"] == []
    outputs = [item for item in synthesis["input"] if item.get("type") == "function_call_output"]
    assert [item["call_id"] for item in outputs] == [call.call_id for call in calls]
    for index, item in enumerate(outputs):
        result = json.loads(item["output"])
        assert result["success"] == (index in {0, 1, 3})
        if not result["success"]:
            assert "tool-call limit" in result["error"]
    assert [event["tool_call_id"] for event in stream_events(response)
            if event["type"] == "tool_started"] == ["call-0", "call-1", "call-3"]


def test_batch_budget_redistributes_capacity_without_modifying_results(
    agent_client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    agent = Agent(
        app.state.llm_client, app.state.mcp_client, app.state.model_config, app.state.agent_config,
    )
    monkeypatch.setattr(agent.agent_config, "max_tool_batch_output_tokens", 26)
    monkeypatch.setattr(agent.agent_config, "max_tool_output_tokens", 20)
    results = [
        ToolResult(call_id=key, name="calculator", success=True, output="x" * size,
                   original_output_tokens=size, output_tokens=size)
        for key, size in [("large", 20), ("small", 2), ("medium", 10)]
    ]
    failed = ToolResult(call_id="failed", name="calculator", success=False, error="Failed")
    before = [result.model_dump() for result in results]

    context = agent._apply_tool_batch_budget([*results, failed])

    assert [context[result.call_id].output_tokens for result in results] == [14, 2, 10]
    assert context["large"].output == "x" * 14
    assert context["large"].truncated is True
    assert context["large"].original_output_tokens == 20
    assert context["failed"] is failed
    assert [result.model_dump() for result in results] == before


def test_structured_truncation_preserves_fetch_metadata_and_search_ranking(
    tool_estimator: TokenEstimator,
) -> None:
    fetched = {"url": "https://example.com/report", "content": 'Quoted "text" ' * 60}
    minimal_fetch = {**fetched, "content": ""}
    fetch_limit = tool_estimator.count_tokens(json.dumps(minimal_fetch)) + 30
    shortened = ToolUtils.truncate_tool_output(json.dumps(fetched), fetch_limit, tool_estimator)
    fetch = json.loads(shortened)
    assert tool_estimator.count_tokens(shortened) <= fetch_limit
    assert fetch["url"] == fetched["url"]
    assert fetch["content"] and fetched["content"].startswith(fetch["content"])
    assert fetch["content"] != fetched["content"]

    first = {
        "title": "First source", "url": "https://example.com/first", "snippet": "Primary source",
    }
    second = {
        "title": "Second source", "url": "https://example.com/second", "snippet": "more " * 60,
    }
    search = {"query": "notes", "results": [first, second]}
    search_limit = tool_estimator.count_tokens(json.dumps({
        **search, "results": [first, {**second, "snippet": "more "}],
    }))
    shortened = ToolUtils.truncate_tool_output(json.dumps(search), search_limit, tool_estimator)
    assert tool_estimator.count_tokens(shortened) <= search_limit
    assert json.loads(shortened) == {**search, "results": [first, {**second, "snippet": "more "}]}
    tight_limit = tool_estimator.count_tokens(json.dumps({**search, "results": [first]}))
    shortened = ToolUtils.truncate_tool_output(json.dumps(search), tight_limit, tool_estimator)
    assert json.loads(shortened) == {**search, "results": [first]}


@pytest.mark.parametrize("case", ["response", "document", "write_failed", "duplicate", "exhausted"])
def test_synthesis_deliverable_and_artifact_events(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    case: str,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    has_research_turn = case in {"duplicate", "exhausted"}
    monkeypatch.setattr(app.state.agent_config, "max_iterations", 2 if has_research_turn else 1)
    if case == "exhausted":
        monkeypatch.setattr(app.state.agent_config, "max_tool_calls", 1)
    if case == "duplicate":
        monkeypatch.setattr(Agent, "_trigger_evaluation", AsyncMock(return_value=None))
    if case == "write_failed":
        monkeypatch.setattr(
            DocumentGeneratorTool, "execute",
            AsyncMock(side_effect=ToolExecutionError("Write failed.")),
        )

    content = "# Synthesized findings"
    summary = "A concise summary of the findings."
    result = SynthesisResult(
        deliverable_type="response" if case == "response" else "document",
        title=None if case == "response" else "Research report",
        content=content,
        summary=summary if case in {"document", "write_failed"} else None,
    )
    replies = []
    if has_research_turn:
        research_call = ResponseFunctionToolCall(
            type="function_call", call_id="research",
            name="document_generation" if case == "duplicate" else "calculator",
            arguments=json.dumps(
                {"title": "Existing report", "content": "# Existing findings"}
                if case == "duplicate" else {"expression": "2+2"},
            ),
        )
        replies.append(completed_response.model_copy(update={"output": [research_call]}))
    replies.append(synthesis_response(completed_response, result))
    create_response.side_effect = replies

    response = agent_client.post("/agent/run", json={"message": "Finish the research."})

    payload = done_payload(response)
    assert payload["status"] == "partial"
    expected_reason = "tool_call_limit" if case == "exhausted" else "iteration_limit"
    assert payload["termination_reason"] == expected_reason
    assert create_response.await_count == (2 if has_research_turn else 1)
    request = create_response.await_args_list[-1].kwargs
    assert request["tools"] == []
    assert request["text"]["format"]["schema"] == SynthesisResult.model_json_schema()
    assert request["text"]["format"]["strict"] is True
    assert payload["usage"]["total_tokens"] == 32 * create_response.await_count
    if case == "document":
        assert payload["content"] == summary
    elif case == "exhausted":
        assert payload["content"] == "The research report has been generated successfully."
    else:
        assert payload["content"].startswith(content)
    events = stream_events(response)
    started, completed = [event for event in events if event.get("step_type") == "synthesis"]
    assert [started["type"], completed["type"]] == ["llm_started", "llm_completed"]
    for field in ("step_id", "iteration", "sequence"):
        assert started[field] == completed[field]
    assert completed["token_usage"]["total_tokens"] == 32

    artifacts = [event for event in events if event["type"] == "artifact_created"]
    service = app.dependency_overrides[get_agent_execution_service]()
    persisted = service.finalize_execution.await_args_list[0].kwargs["artifacts"]
    assert [item.model_dump(mode="json") for item in persisted] == [
        event["artifact"] for event in artifacts
    ]
    files = list((tmp_path / "storage").glob("*.md"))
    if case in {"document", "duplicate", "exhausted"}:
        assert len(artifacts) == len(files) == 1
        assert files[0].read_text(encoding="utf-8") == (
            "# Existing findings" if case == "duplicate" else content
        )
        tool_outcome = next(e for e in events if e["type"] == "tool_completed"
                            and e["tool_name"] == "document_generation")
        assert artifacts[0]["operation_id"] == tool_outcome["step_id"]
        assert tool_outcome["iteration"] == (1 if case == "duplicate" else started["iteration"])
        assert payload["tool_calls_count"] == (2 if case == "exhausted" else 1)
    else:
        assert artifacts == files == []
        if case == "write_failed":
            assert "The report could not be saved" in payload["content"]
            assert payload["tool_execution_count"]["failed_tools"] == 1
            tool_started = next(event for event in events if event["type"] == "tool_started")
            tool_error = next(event for event in events if event["type"] == "tool_error")
            assert tool_started["step_id"] == tool_error["step_id"]
            assert tool_started["tool_call_id"] == tool_error["tool_call_id"]
        else:
            assert payload["content"] == content
            assert payload["tool_calls_count"] == 0


def test_invalid_structured_synthesis_closes_the_operation_with_an_error(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_iterations", 1)
    create_response.return_value = completed_response

    response = agent_client.post("/agent/run", json={"message": "Finish the research."})

    assert error_payload(response)["error"] == "Invalid synthesis response."
    events = stream_events(response)
    started, failed = [event for event in events if event.get("step_type") == "synthesis"]
    assert [started["type"], failed["type"]] == ["llm_started", "llm_error"]
    assert started["step_id"] == failed["step_id"]
    assert failed["error_code"] == "invalid_response"
    assert failed["token_usage"]["total_tokens"] == 32
    assert all(event["type"] != "artifact_created" for event in events)
    create_response.assert_awaited_once()
