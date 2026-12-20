import asyncio
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import TypeAdapter
from stream_support import execute_batch

from app.dto.events.ExecutionEvent import (
    ArtifactCreatedEvent,
    ExecutionEvent,
    FinishedOperationEvent,
    OperationEvent,
    ToolStartedEvent,
)
from app.dto.llms.LLMResponse import LLMResponse
from app.dto.metrics.TokenUsage import TokenUsage
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.enums.ExecutionStepType import ExecutionStepType
from app.infraestructure.PublisherService import PublisherService
from app.infraestructure.SerializeService import SerializeService
from app.infraestructure.TokenEstimator import TokenEstimator
from app.state.ExecutionState import ExecutionState
from app.tools.implementations.document_generator.DocumentGeneratorResult import (
    DocumentGeneratorResult,
)
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)
from app.tools.ToolBatchExecutor import ToolBatchExecutor
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry


def test_publisher_drains_fifo_and_correlates_sse_operations() -> None:
    async def verify() -> None:
        state = ExecutionState(iteration=1)
        publisher = PublisherService()
        other = PublisherService()
        await publisher.publish_metadata_event(state.execution_id, state.execution_id)
        await publisher.publish_iteration_started(state)
        call = ToolCall(call_id="call", name="calculator", arguments="{}")
        response = LLMResponse(
            id="model", model="model", status="completed", output_text="",
            output_items=[], usage=TokenUsage(total_tokens=5), execution_time=0.1,
        )
        now = datetime.now(UTC)
        research = state.create_operation_context()
        tool = state.create_operation_context()
        synthesis = state.create_operation_context()
        compression = state.create_operation_context()
        await publisher.publish_llm_started(research)
        await publisher.publish_llm_outcome(research, now, response)
        await publisher.publish_tool_started(tool, call)
        await publisher.publish_tool_error(tool, now, call, 0.1, "execution_failed")
        await publisher.publish_llm_started(synthesis, ExecutionStepType.SYNTHESIS)
        await publisher.publish_llm_error(
            synthesis, now, 0.1, "rate_limit", ExecutionStepType.SYNTHESIS,
        )
        await publisher.publish_llm_started(compression, ExecutionStepType.CONTEXT_COMPRESSION)
        await publisher.publish_context_compressed(compression, now, response, 10)
        await publisher.close()
        await other.close()

        events = [event async for event in publisher.subscribe()]
        assert [event.type.value for event in events] == [
            "metadata", "iteration_started", "llm_started", "llm_completed", "tool_started",
            "tool_error", "llm_started", "llm_error", "llm_started", "context_compressed",
        ]
        assert [event async for event in other.subscribe()] == []
        adapter = TypeAdapter(ExecutionEvent)
        for start, finish in zip(events[2::2], events[3::2], strict=True):
            assert isinstance(start, OperationEvent)
            assert isinstance(finish, FinishedOperationEvent)
            assert (start.step_id, start.sequence, start.execution_id, start.iteration) == (
                finish.step_id, finish.sequence, finish.execution_id, finish.iteration,
            )
            wire = SerializeService.serialize_event(finish)
            assert wire.startswith(f"event: {finish.type.value}\n")
            assert adapter.validate_json(wire.split("\ndata: ", 1)[1]) == finish
        assert [ctx.sequence for ctx in (research, tool, synthesis, compression)] == [1, 2, 3, 4]
        assert len({ctx.step_id for ctx in (research, tool, synthesis, compression)}) == 4

    asyncio.run(asyncio.wait_for(verify(), 2))


@pytest.mark.parametrize("case", ["success", "write_failure", "invalid_metadata"])
def test_exclusive_document_tool_publishes_only_valid_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str, tool_estimator: TokenEstimator,
) -> None:
    async def verify() -> None:
        storage = tmp_path / "existing-file" if case == "write_failure" else tmp_path
        if case == "write_failure":
            storage.write_text("Blocks directory creation", encoding="utf-8")
        tool = DocumentGeneratorTool(storage)
        registry = ToolRegistry()
        registry.register_tool(tool)
        executor = ToolBatchExecutor(ToolExecutor(registry, tool_estimator))
        call = ToolCall(
            call_id="document", name=tool.name, arguments='{"title":"Report","content":"# Report"}',
        )
        if case == "invalid_metadata":
            monkeypatch.setattr(executor.tool_executor, "execute_tool", AsyncMock(
                return_value=ToolResult(
                    call_id=call.call_id, name=call.name, success=True, output="invalid JSON",
                ),
            ))

        publisher = PublisherService()
        result, = await execute_batch(executor, [call], 2, publisher)
        await publisher.close()
        events = [event async for event in publisher.subscribe()]
        started = events[0]
        assert isinstance(started, ToolStartedEvent)
        assert isinstance(events[1], FinishedOperationEvent)
        assert events[1].step_id == started.step_id
        if case == "success":
            assert result.success and result.output
            document = DocumentGeneratorResult.model_validate_json(result.output)
            assert (storage / document.filename).read_text(encoding="utf-8") == "# Report"
            assert [event.type.value for event in events] == [
                "tool_started", "tool_completed", "artifact_created",
            ]
            artifact = events[-1]
            assert isinstance(artifact, ArtifactCreatedEvent)
            assert artifact.operation_id == str(started.step_id)
            assert artifact.artifact.file_path == document.filename
        else:
            assert not result.success
            assert [event.type.value for event in events] == ["tool_started", "tool_error"]
            if case == "invalid_metadata":
                assert result.error == "Invalid document metadata."

    asyncio.run(asyncio.wait_for(verify(), 2))
