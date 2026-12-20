import json
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Request
from openai import APIConnectionError
from openai.types.responses import Response, ResponseFunctionToolCall, ResponseOutputMessage
from stream_support import stream_events

from app.core.dependencies import get_agent_execution_service
from app.dto.events.ExecutionEvent import EvaluationEvent, LLMErrorEvent
from app.mappers.PersistenceMappers import PersistenceMappers


@pytest.mark.parametrize(
    "case", ["pass", "reject", "invalid_response", "incomplete", "connection", "budget", "limit"],
)
def test_artifact_evaluation_records_a_step_and_keeps_the_run_usable(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    if case == "budget":
        monkeypatch.setenv("MAX_ALLOWED_INPUT_TOKENS", "1")
    if case == "limit":
        monkeypatch.setenv("MAX_EVALUATIONS", "0")

    document = ResponseFunctionToolCall(
        type="function_call", call_id="report", name="document_generation",
        arguments=json.dumps({"title": "Notes", "content": "# Field notes"}),
    )
    evaluation_data = {
        "passed": case != "reject",
        "score": 7 if case == "reject" else 9,
        "feedback": "Add the missing source." if case == "reject" else "The report is supported.",
        "missing_requirements": ["Source citation"] if case == "reject" else [],
        "unsupported_claims": ["Unverified date"] if case == "reject" else [],
    }
    output = ResponseOutputMessage.model_validate({
        "id": "evaluation", "type": "message", "role": "assistant", "status": "completed",
        "content": [{
            "type": "output_text", "annotations": [],
            "text": "invalid JSON" if case == "invalid_response" else json.dumps(evaluation_data),
        }],
    })
    evaluation = completed_response.model_copy(update={
        "output": [output], "status": "incomplete" if case == "incomplete" else "completed",
    })
    responses: list[Response | Exception] = [
        completed_response.model_copy(update={"output": [document]}),
    ]
    if case == "connection":
        responses.append(APIConnectionError(request=Request("POST", "https://example.com")))
    elif case not in {"budget", "limit"}:
        responses.append(evaluation)
    if case != "pass":
        responses.append(completed_response)
    create_response.side_effect = responses

    response = agent_client.post("/agent/run", json={"message": "Generate a research report"})
    events = stream_events(response)
    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "completed"
    app = agent_client.app
    assert isinstance(app, FastAPI)
    execution_service = app.dependency_overrides[get_agent_execution_service]()
    steps = execution_service.finalize_execution.await_args.kwargs["steps"]
    evaluation_rows = [step for step in steps if step.step_type.value == "evaluation"]
    evaluation_events = [event for event in events if event.get("step_type") == "evaluation"]

    if case == "limit":
        assert evaluation_rows == evaluation_events == []
        assert create_response.await_count == 2
        return

    started, outcome = evaluation_events
    assert started["type"] == "llm_started"
    assert started["step_id"] == outcome["step_id"]
    assert started["sequence"] == outcome["sequence"]
    assert started["iteration"] == outcome["iteration"] == 1
    assert outcome["execution_time"] >= 0
    assert len(evaluation_rows) == 1

    if case in {"pass", "reject"}:
        assert outcome["type"] == "evaluation"
        assert outcome["status"] == "completed"
        assert outcome["evaluation_result"]["passed"] == (case == "pass")
        result = outcome["evaluation_result"]
        assert result["missing_requirements"] == evaluation_data["missing_requirements"]
        assert result["unsupported_claims"] == evaluation_data["unsupported_claims"]
        persisted = PersistenceMappers.from_step_event(EvaluationEvent.model_validate(outcome))
        assert evaluation_rows == [persisted]
        assert persisted.output_data == {"evaluation_result": outcome["evaluation_result"]}
    else:
        assert outcome["type"] == "llm_error"
        assert outcome["status"] == "failed"
        assert outcome["error_code"] == ("incomplete" if case == "budget" else case)
        assert evaluation_rows == [
            PersistenceMappers.from_step_event(LLMErrorEvent.model_validate(outcome)),
        ]

    expected_usage = 0 if case in {"budget", "connection"} else 32
    assert (outcome["token_usage"] or {}).get("total_tokens", 0) == expected_usage
    run = events[-1]["response"]
    assert run["usage"]["total_tokens"] == (32 if case == "pass" else 64) + expected_usage
    if expected_usage:
        assert run["execution_times"]["llm_execution_time"] >= outcome["execution_time"]
    if case == "pass":
        assert run["termination_reason"] == "evaluation_passed"
        assert run["content"] == ""
    else:
        assert any(
            event["type"] == "iteration_started" and event["iteration"] == 2
            for event in events
        )
        if case == "reject":
            assert any(
                "Add the missing source." in item.get("content", "")
                for item in create_response.await_args_list[-1].kwargs["input"]
            )
