import asyncio
import json
from copy import deepcopy
from datetime import UTC, datetime
from itertools import chain
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai.types.responses import Response, ResponseInputParam
from pydantic import ValidationError
from stream_support import done_payload

from app.config.AgentConfig import AgentConfig
from app.core.dependencies import get_artifact_service, get_session_service
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.persistence.SessionDTO import SessionDTO
from app.infraestructure.SummaryService import SummaryService
from app.state.ResearchState import ResearchState


@pytest.mark.parametrize("protected_count", [0, 1, 2])
def test_research_context_orders_and_compresses_complete_iterations(protected_count: int) -> None:
    research = ResearchState(request_message="Original question", summary="Prior summary")
    iterations: list[ResponseInputParam] = [
        [
            {"type": "function_call", "name": "calculator", "call_id": call_id, "arguments": "{}"},
            {"type": "function_call_output", "call_id": call_id, "output": call_id},
        ]
        for call_id in ("first", "second", "third")
    ]
    for iteration in iterations:
        research.register_iteration(iteration, protected_count)

    all_items = list(chain.from_iterable(iterations))
    split = len(iterations) - protected_count
    protected = iterations[split:]
    protected_items = list(chain.from_iterable(protected))
    snapshot = research.model_dump()

    assert research.recent_iterations == protected
    assert research.unsummarized_items == all_items[:split * 2]
    assert research.execution_history == all_items
    assert research.build_context() == [
        {"role": "user", "content": "Original question"},
        {
            "role": "assistant",
            "content": "Previous research summary from the actual execution:\nPrior summary",
        },
        *all_items,
    ]
    assert research.build_context(after_compression=True) == [
        {"role": "user", "content": "Original question"},
        {
            "role": "assistant",
            "content": "Previous research summary from the actual execution:\n",
        },
        *protected_items,
    ]
    assert research.model_dump() == snapshot

    research.update_summary("Updated summary")

    assert research.unsummarized_items == []
    assert research.recent_iterations == protected
    assert research.execution_history == all_items
    assert research.build_context() == [
        {"role": "user", "content": "Original question"},
        {
            "role": "assistant",
            "content": "Previous research summary from the actual execution:\nUpdated summary",
        },
        *protected_items,
    ]


def test_research_configuration_rejects_negative_retention() -> None:
    with pytest.raises(ValidationError, match="recent_iterations_to_preserve"):
        AgentConfig(recent_iterations_to_preserve=-1)


def test_summary_service_rolls_forward_the_previous_summary_and_respects_caps(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "execution_summary_max_output_tokens", 64)
    service = SummaryService(app.state.llm_client, app.state.model_config, app.state.agent_config)
    research = ResearchState(request_message="Original question")
    research.register_iteration([{
        "type": "reasoning",
        "id": "test",
        "summary": [],
        "encrypted_content": "encrypted-context",
    }], 0)
    original_items = deepcopy(research.unsummarized_items)
    create_response.return_value = completed_response

    first = asyncio.run(service.summarize(service.build_context(research), 32))
    assert research.unsummarized_items == original_items
    research.update_summary(first.output_text)
    recent_item = {"role": "assistant", "content": "New research"}
    research.register_iteration([{"role": "assistant", "content": "New research"}], 0)
    asyncio.run(service.summarize(service.build_context(research), 100))

    first_request, second_request = (call.kwargs for call in create_response.await_args_list)
    assert first_request["max_output_tokens"] == 32
    assert second_request["max_output_tokens"] == 64
    for request in (first_request, second_request):
        assert request["instructions"] == SummaryService.SUMMARY_PROMPT
        assert request["tools"] == []
    assert json.loads(first_request["input"][0]["content"]) == {
        "original_request": "Original question",
        "previous_summary": "",
        "research_items": [{"type": "reasoning", "id": "test", "summary": []}],
    }
    assert json.loads(second_request["input"][0]["content"]) == {
        "original_request": "Original question",
        "previous_summary": first.output_text,
        "research_items": [recent_item],
    }


def test_agent_endpoint_reads_session_memory_and_bounded_artifact_context(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    now = datetime.now(UTC)
    session_id = uuid4()
    sessions = app.dependency_overrides[get_session_service]()
    sessions.resolve_session.return_value = SessionDTO(
        id=session_id, title="Research", summary="Prior finding", created_at=now, updated_at=now,
    )
    sessions.resolve_session.side_effect = None
    artifacts = app.dependency_overrides[get_artifact_service]()
    recent = [
        ArtifactDTO(filename=name, file_path=name, artifact_type="markdown")
        for name in ("missing.md", "oversized.md", "small.md")
    ]
    artifacts.get_recent_artifacts_by_session_id.return_value = recent
    artifacts.read_artifact_content.side_effect = [
        FileNotFoundError(), "Oversized " * 100, "Small document finding",
    ]
    monkeypatch.setattr(app.state.agent_config, "max_recent_artifacts", 3)
    monkeypatch.setattr(app.state.agent_config, "artifact_context_token_budget", 100)
    create_response.return_value = completed_response

    response = agent_client.post(
        "/agent/run", json={"session_id": str(session_id), "message": "Follow up"}
    )

    assert done_payload(response)["usage"]["total_tokens"] == 32
    create_response.assert_awaited_once()
    call = create_response.await_args
    assert call is not None
    provider_input = call.kwargs["input"]
    assert provider_input[0] == {"role": "user", "content": "Follow up"}
    assert provider_input[1]["role"] == provider_input[2]["role"] == "developer"
    assert provider_input[1]["content"].endswith("Prior finding")
    assert provider_input[2]["content"].endswith("Document: small.md\nSmall document finding")
    sessions.resolve_session.assert_awaited_once_with(session_id, title="Follow up")
    artifacts.get_recent_artifacts_by_session_id.assert_awaited_once_with(session_id, 3)
