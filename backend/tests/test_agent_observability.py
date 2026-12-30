import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai.types.responses import Response, ResponseFunctionToolCall, ResponseOutputMessage
from stream_support import done_payload, execute_batch, synthesis_response

from app.dto.events.OperationContext import OperationContext
from app.dto.metrics.TimeDistribution import TimeDistribution
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.enums.ToolExecutionStatus import ToolExecutionStatus
from app.infraestructure.PublisherService import PublisherService
from app.infraestructure.TokenEstimator import TokenEstimator
from app.mappers.ToolMappers import ToolMappers
from app.state.AgentState import AgentState
from app.state.ExecutionState import ExecutionState
from app.state.ResearchState import ResearchState
from app.tools.implementations.calculator.CalculatorParameters import CalculatorParameters
from app.tools.implementations.calculator.CalculatorTool import CalculatorTool
from app.tools.implementations.document_generator.DocumentGeneratorResult import (
    DocumentGeneratorResult,
)
from app.tools.ToolBatchExecutor import ToolBatchExecutor
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry


def test_agent_state_initializes_independent_execution_and_research_state() -> None:
    first = AgentState(research=ResearchState(request_message="First request"))
    second = AgentState(research=ResearchState(request_message="Second request"))

    assert first.execution.iteration == second.execution.iteration == 0
    assert first.execution.usage is second.execution.usage is None
    assert first.research.request_message == "First request"
    first.execution.register_tool_call("calculator")
    first.research.register_iteration([{"role": "user", "content": "Past request"}], 1)
    first.research.register_iteration([{"role": "user", "content": "Recent request"}], 1)
    first.research.generated_document_ids.append("first-document")

    assert second.execution.tool_call_history == {}
    assert second.research.model_dump() == {
        "request_message": "Second request",
        "session_summary": None,
        "artifact_context": None,
        "summary": "",
        "recent_iterations": [],
        "unsummarized_items": [],
        "execution_history": [],
        "generated_document_ids": [],
        "latest_artifact_content": None,
        "evidence": [],
        "evaluation_feedback": None,
    }


def test_time_distribution_defaults_and_fractional_overhead() -> None:
    timers = TimeDistribution()
    assert timers.model_dump() == {
        "llm_execution_time": 0.0,
        "tools_execution_time": 0.0,
        "overhead_execution_time": 0.0,
    }
    timers.calculate_overhead(0.0)
    assert timers.overhead_execution_time == 0.0
    timers.calculate_overhead(1.0)
    assert timers.overhead_execution_time == 1.0

    timers.llm_execution_time = 0.1
    timers.tools_execution_time = 0.2
    timers.calculate_overhead(0.3)
    assert timers.overhead_execution_time == pytest.approx(0.0, abs=1e-12)

    timers.calculate_overhead(0.5)
    assert timers.overhead_execution_time == pytest.approx(0.2)
    assert sum(timers.model_dump().values()) == pytest.approx(0.5)


def test_registering_tool_outcomes_updates_metrics_without_spending_budget() -> None:
    state = ExecutionState(iteration=2, tool_calls_count=1)
    other_run = ExecutionState()
    for index, status in enumerate(ToolExecutionStatus, start=1):
        success = status is ToolExecutionStatus.COMPLETED
        result = ToolResult(
            call_id=f"call_{index}",
            name="calculator",
            success=success,
            output="sensitive result" if success else None,
            error=None if success else "failed",
            execution_time=0.25 if success else None,
        )
        metric = ToolMappers.map_tool_metrics(result, state.iteration, status)
        state.register_tool_execution(metric)
        serialized = metric.model_dump(mode="json")
        assert serialized == {
            "call_id": result.call_id,
            "name": result.name,
            "iteration": 2,
            "success": success,
            "status": status.value,
            "execution_time": result.execution_time,
        }
        assert state.tool_execution_count.total_tools == index

    assert state.tool_execution_count.model_dump() == {
        "successful_tools": 1,
        "failed_tools": 1,
        "rejected_tools": 1,
        "cancelled_tools": 1,
        "total_tools": 4,
    }
    assert len(state.tool_executions) == 4
    assert state.tool_calls_count == 1
    state.finalize_timing(0.25)
    assert other_run.execution_times == TimeDistribution()
    assert other_run.tool_execution_count.total_tools == 0
    assert other_run.tool_executions == []


@pytest.mark.parametrize(("name", "arguments"), [("unknown", "{}"), ("calculator", "{}")])
def test_uninvoked_tools_have_no_execution_time(
    monkeypatch: pytest.MonkeyPatch, name: str, arguments: str, tool_estimator: TokenEstimator
) -> None:
    registry = ToolRegistry()
    registry.register_tool(CalculatorTool())
    timer = Mock()
    monkeypatch.setattr("app.tools.ToolExecutor.perf_counter", timer)

    result = asyncio.run(
        ToolExecutor(registry, tool_estimator).execute_tool(
            ToolCall(call_id="call", name=name, arguments=arguments), 4000,
        )
    )

    assert result.success is False
    assert result.execution_time is None
    timer.assert_not_called()


def test_individual_tool_timing_excludes_semaphore_wait(
    monkeypatch: pytest.MonkeyPatch, tool_estimator: TokenEstimator
) -> None:
    registry = ToolRegistry()
    calculator = CalculatorTool()
    registry.register_tool(calculator)
    batch_executor = ToolBatchExecutor(ToolExecutor(registry, tool_estimator))
    clock = 0.0

    async def verify() -> None:
        queued = asyncio.Event()
        execute_with_semaphore = batch_executor._execute_with_semaphore

        async def watch_queue(
            call: ToolCall, semaphore: asyncio.Semaphore,
            context: OperationContext, publisher: PublisherService,
            max_tool_output_tokens: int,
        ) -> ToolResult:
            if call.call_id == "second":
                assert semaphore.locked()
                queued.set()
            return await execute_with_semaphore(
                call, semaphore, context, publisher, max_tool_output_tokens,
            )

        async def calculate(arguments: CalculatorParameters) -> str:
            nonlocal clock
            if arguments.expression == "1":
                await queued.wait()
                clock += 1.5
            else:
                clock += 0.25
            return arguments.expression

        monkeypatch.setattr(batch_executor, "_execute_with_semaphore", watch_queue)
        monkeypatch.setattr(calculator, "execute", calculate)
        calls = [
            ToolCall(call_id="first", name="calculator", arguments='{"expression":"1"}'),
            ToolCall(call_id="second", name="calculator", arguments='{"expression":"2"}'),
        ]
        results = await asyncio.wait_for(execute_batch(batch_executor, calls, 1), timeout=2)

        assert [result.execution_time for result in results] == [1.5, 0.25]
        assert [result.output for result in results] == ["1", "2"]

    monkeypatch.setattr("app.tools.ToolExecutor.perf_counter", lambda: clock)
    asyncio.run(verify())


def test_synthesis_serializes_accumulated_wall_time_and_ordered_tool_metrics(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_identical_tool_calls", 1)
    monkeypatch.setattr(app.state.agent_config, "max_tool_calls", 5)
    monkeypatch.setattr(
        "app.agents.Agent.perf_counter",
        Mock(side_effect=[0.0, 0.5, 3.0, 5.0, 5.25, 5.5, 8.0, 9.5, 9.75, 14.0]),
    )
    monkeypatch.setattr(
        "app.client.OpenAIClient.perf_counter",
        Mock(side_effect=[1.0, 3.0, 5.25, 5.5, 6.0, 8.0, 10.0, 13.0])
    )
    monkeypatch.setattr(
        "app.tools.ToolExecutor.perf_counter",
        Mock(side_effect=[3.0, 3.125, 4.75, 4.875, 4.875, 5.0, 8.0, 9.0]),
    )

    release_first = asyncio.Event()

    async def calculate(arguments: CalculatorParameters) -> str:
        if arguments.expression == "1":
            await release_first.wait()
        elif arguments.expression == "2":
            release_first.set()
        return "raw calculator output"

    monkeypatch.setattr(app.state.tool_registry.get_tool("calculator"), "execute", calculate)
    save_document = AsyncMock(return_value=DocumentGeneratorResult(
        document_id="document", title="Notes", filename="report.md", size_bytes=6,
    ).model_dump_json())
    monkeypatch.setattr(
        app.state.tool_registry.get_tool("document_generation"), "execute", save_document
    )

    calls = [
        ResponseFunctionToolCall(
            type="function_call", call_id=call_id, name=name, arguments=json.dumps(arguments)
        )
        for call_id, name, arguments in [
            ("first", "calculator", {"expression": "1"}),
            ("second", "calculator", {"expression": "2"}),
            ("document", "document_generation", {"title": "Notes", "content": "Report"}),
            ("repeat", "calculator", {"expression": "1"}),
            ("last", "calculator", {"expression": "3"}),
        ]
    ]
    evaluation_output = ResponseOutputMessage.model_validate({
        "id": "evaluation", "type": "message", "role": "assistant", "status": "completed",
        "content": [{
            "type": "output_text", "annotations": [],
            "text": json.dumps({
                "passed": False, "score": 7, "feedback": "Add more detail.",
                "missing_requirements": [], "unsupported_claims": [],
            }),
        }],
    })
    create_response.side_effect = [
        completed_response.model_copy(update={"output": calls[:3]}),
        completed_response.model_copy(update={"output": [evaluation_output], "usage": None}),
        completed_response.model_copy(update={"output": calls[3:]}),
        synthesis_response(completed_response),
    ]

    response = agent_client.post("/agent/run", json={"message": "Run the report."})

    assert response.status_code == 200
    payload = done_payload(response)
    assert "execution_id" not in payload
    assert payload["status"] == "partial"
    assert payload["termination_reason"] == "iteration_limit"
    assert payload["iterations"] == 3
    assert payload["usage"]["total_tokens"] == 96
    assert payload["total_execution_time"] == 14.0
    assert payload["execution_times"] == {
        "llm_execution_time": 7.25,
        "tools_execution_time": 3.5,
        "overhead_execution_time": 3.25,
    }
    assert payload["tool_execution_count"] == {
        "successful_tools": 4,
        "failed_tools": 0,
        "rejected_tools": 1,
        "cancelled_tools": 0,
        "total_tools": 5,
    }
    assert payload["tool_executions"] == [
        {
            "call_id": call.call_id,
            "name": call.name,
            "iteration": iteration,
            "success": duration is not None,
            "status": "completed" if duration is not None else "rejected",
            "execution_time": duration,
        }
        for call, iteration, duration in zip(
            calls, [1, 1, 1, 2, 2], [1.875, 1.625, 0.125, None, 1.0], strict=True
        )
    ]
    assert sum(item["execution_time"] or 0 for item in payload["tool_executions"]) == 4.625

    evaluation_request = create_response.await_args_list[1].kwargs
    assert evaluation_request["tools"] == []
    assert evaluation_request["text"]["format"]["name"] == "evaluation_result"
    synthesis_request = create_response.await_args_list[3].kwargs
    assert synthesis_request["tools"] == []
    outputs = [
        item for item in synthesis_request["input"] if item.get("type") == "function_call_output"
    ]
    assert [item["call_id"] for item in outputs] == [call.call_id for call in calls]
    assert all(
        set(json.loads(item["output"])) == {"success", "output", "error", "truncated"}
        for item in outputs
    )
    save_document.assert_awaited_once()
