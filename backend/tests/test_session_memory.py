import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock
from uuid import UUID, uuid4

import pytest
import tiktoken
from stream_support import answer

from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.config.registry.ModelCapabilitiesRegistry import MODEL_CAPABILITIES
from app.dto.llms.LLMRequest import LLMRequest
from app.dto.llms.LLMResponse import LLMResponse
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.tools.ToolCall import ToolCall
from app.exceptions.custom_exceptions.LLMExceptions import LLMConnectionError
from app.infraestructure.SessionOperationManager import SessionOperationManager
from app.infraestructure.SummaryService import SummaryService
from app.infraestructure.TokenEstimator import TokenEstimator
from app.models.Session import Session
from app.repositories.SessionRepository import SessionRepository
from app.services.ArtifactService import ArtifactService
from app.services.SessionService import SessionService


@pytest.fixture
def stored_session() -> Session:
    now = datetime.now(UTC)
    return Session(id=uuid4(), title="Research", summary=None, created_at=now, updated_at=now)


@pytest.fixture
def memory(
    tmp_path: Path, stored_session: Session, tokenizer_encoding: tiktoken.Encoding,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[SessionService, MagicMock, Mock]:
    factory = MagicMock()
    factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=stored_session)
    factory.begin.return_value.__aenter__.return_value.get = AsyncMock(return_value=stored_session)
    async def update_summary(repo: SessionRepository, session_id: UUID, summary: str) -> bool:
        record = await repo.find_by_id(session_id)
        if record is None:
            return False
        record.summary = summary
        return True

    monkeypatch.setattr(SessionRepository, "update_summary", update_summary)
    llm = Mock(spec=LLMClient)
    summary = SummaryService(llm, ModelConfig(), AgentConfig())
    service = SessionService(
        factory, SessionOperationManager(),
        summary_service=summary, artifact_service=ArtifactService(factory, tmp_path),
    )
    return service, factory, llm


def summary_response(**updates: object) -> LLMResponse:
    return LLMResponse(
        id="summary", model="test", status="completed", output_text=" Updated memory ",
        output_items=[], usage=None,
    ).model_copy(update=updates)


def test_rolls_forward_memory_in_short_transactions_with_current_artifacts(
    memory: tuple[SessionService, MagicMock, Mock],
    stored_session: Session,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    service, factory, llm = memory
    (tmp_path / "report.md").write_text("New source excerpt", encoding="utf-8")
    (tmp_path / "old.md").write_text("Historical artifact detail", encoding="utf-8")
    artifacts = [
        ArtifactDTO(filename=name, file_path=name, artifact_type="markdown")
        for name in ("missing.md", "report.md")
    ]
    response = answer()
    snapshot = response.model_dump()

    async def generate(request: LLMRequest) -> LLMResponse:
        call_number = llm.generate.await_count
        assert factory.return_value.__aexit__.await_count == call_number
        assert factory.begin.call_count == call_number - 1
        return summary_response(output_text=f" Memory {call_number} ")

    llm.generate.side_effect = generate
    asyncio.run(service.trigger_summarization(stored_session.id, "First request", response, []))
    assert stored_session.summary == "Memory 1"

    asyncio.run(
        service.trigger_summarization(stored_session.id, "Follow-up request", response, artifacts)
    )
    assert stored_session.summary == "Memory 2"
    assert factory.begin.return_value.__aexit__.await_count == 2
    assert response.model_dump() == snapshot
    assert "Skipping unreadable session summary artifact" in caplog.text

    first, second = [call.args[0] for call in llm.generate.await_args_list]
    assert first.specific_system_prompt == second.specific_system_prompt
    assert first.specific_system_prompt == SummaryService.SESSION_SUMMARY_PROMPT
    assert first.tools == second.tools == []
    assert json.loads(first.input[0]["content"]) == {
        "previous_summary": None,
        "latest_request": "First request",
        "final_response": "Result",
        "research_summary": "Saved summary",
        "new_artifacts": [],
    }
    assert json.loads(second.input[0]["content"]) == {
        "previous_summary": "Memory 1",
        "latest_request": "Follow-up request",
        "final_response": "Result",
        "research_summary": "Saved summary",
        "new_artifacts": [{
            "filename": "report.md",
            "reference": "report.md",
            "content": "New source excerpt",
        }],
    }


@pytest.mark.parametrize(
    "result",
    [
        summary_response(status="failed"),
        summary_response(status="incomplete"),
        summary_response(incomplete_reason="max_output_tokens"),
        summary_response(output_text=" \n "),
        summary_response(tool_calls=[ToolCall(call_id="call", name="tool", arguments="{}")]),
        LLMConnectionError("Provider unavailable"),
    ],
    ids=["failed", "incomplete", "incomplete-reason", "empty", "tool-call", "provider-exception"],
)
def test_preserves_memory_when_generation_fails(
    memory: tuple[SessionService, MagicMock, Mock],
    stored_session: Session,
    result: LLMResponse | Exception,
    caplog: pytest.LogCaptureFixture,
) -> None:
    service, factory, llm = memory
    stored_session.summary = "Previous memory"
    if isinstance(result, Exception):
        llm.generate.side_effect = result
    else:
        llm.generate.return_value = result

    asyncio.run(service.trigger_summarization(stored_session.id, "Question", answer(), []))

    llm.generate.assert_awaited_once()
    factory.begin.assert_not_called()
    assert stored_session.summary == "Previous memory"
    assert "Session summary" in caplog.text


@pytest.mark.parametrize("large_fields", [False, True])
def test_session_summary_reserves_model_capacity(
    memory: tuple[SessionService, MagicMock, Mock],
    large_fields: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, _, llm = memory
    summary = service.summary_service
    assert summary is not None
    estimate = TokenEstimator(summary.model_config.model)
    model = summary.model_config.model
    prompt = SummaryService.SESSION_SUMMARY_PROMPT
    window = estimate.count_tokens(prompt) + 620
    monkeypatch.setitem(MODEL_CAPABILITIES, model, MODEL_CAPABILITIES[model].model_copy(update={
        "context_window": window, "max_output_tokens": 64,
    }))
    monkeypatch.setattr(summary.model_config, "max_output_tokens", 128)
    monkeypatch.setattr(summary.agent_config, "session_summary_max_output_tokens", 90)
    monkeypatch.setattr(summary.agent_config, "input_safety_margin", 32)
    llm.generate.return_value = summary_response()
    long_text = "research " * 4000
    fields: dict[str, str | None] = {
        "previous_summary": "Previous " + long_text if large_fields else "Previous",
        "latest_request": "Request " + long_text if large_fields else "Request",
        "final_response": "Final " + long_text if large_fields else "Final",
        "research_summary": "Summary " + long_text if large_fields else "Summary",
    }
    artifacts = [
        {"filename": "large.md", "reference": "large.md", "content": long_text},
        {"filename": "small.md", "reference": "small.md", "content": "New finding"},
    ]
    assert asyncio.run(summary.summarize_session(fields, artifacts, estimate)) == "Updated memory"

    request = llm.generate.await_args.args[0]
    assert request.max_output_tokens == 64
    assert estimate.estimate_request_tokens(prompt, request.input, []) + 64 + 32 <= window
    context = json.loads(request.input[0]["content"])
    assert long_text not in request.input[0]["content"]
    assert all(
        context[field].startswith(value.split()[0])
        for field, value in fields.items() if value is not None
    )
    if not large_fields:
        assert context["new_artifacts"] == [
            {"filename": "large.md", "reference": "large.md"},
            artifacts[1],
        ]


def test_session_summary_skips_generation_when_prompt_cannot_fit(
    memory: tuple[SessionService, MagicMock, Mock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, _, llm = memory
    summary = service.summary_service
    assert summary is not None
    monkeypatch.setattr(summary.agent_config, "input_safety_margin", 0)
    monkeypatch.setattr(summary.agent_config, "session_summary_max_output_tokens", 32)
    model = summary.model_config.model
    monkeypatch.setitem(MODEL_CAPABILITIES, model, MODEL_CAPABILITIES[model].model_copy(update={
        "context_window": 48,
    }))
    result = asyncio.run(
        summary.summarize_session({"latest_request": "Question"}, [], TokenEstimator(model))
    )

    assert result is None
    llm.generate.assert_not_awaited()


def test_memory_updates_serialize_per_session_and_run_across_sessions(
    memory: tuple[SessionService, MagicMock, Mock],
    stored_session: Session,
) -> None:
    service, factory, llm = memory
    other_id = uuid4()
    now = datetime.now(UTC)
    other = Session(id=other_id, title="Other", summary=None, created_at=now, updated_at=now)
    rows = {stored_session.id: stored_session, other_id: other}
    factory.return_value.__aenter__.return_value.get.side_effect = lambda _, key: rows[key]
    factory.begin.return_value.__aenter__.return_value.get.side_effect = lambda _, key: rows[key]

    async def verify() -> None:
        first_started = asyncio.Event()
        finish_first = asyncio.Event()
        second_used: list[str] = []

        async def generate(request: LLMRequest) -> LLMResponse:
            content = dict(request.input[0]).get("content")
            assert isinstance(content, str)
            context = json.loads(content)
            name = context["latest_request"]
            if name == "first":
                first_started.set()
                await finish_first.wait()
            if name == "second":
                second_used.append(context["previous_summary"])
            return summary_response(output_text=name)

        llm.generate.side_effect = generate
        service.schedule_summarization(stored_session.id, "first", answer(), [])
        await asyncio.wait_for(first_started.wait(), 2)
        service.schedule_summarization(stored_session.id, "second", answer(), [])
        try:
            await asyncio.wait_for(
                service.trigger_summarization(other_id, "independent", answer(), []), 2
            )
            assert other.summary == "independent"
            assert stored_session.summary is None
            assert llm.generate.await_count == 2
        finally:
            finish_first.set()
            await asyncio.wait_for(asyncio.gather(*service._summary_tasks), 2)

        assert second_used == ["first"]
        assert stored_session.summary == "second"
        assert not service._summary_tasks

    asyncio.run(verify())
