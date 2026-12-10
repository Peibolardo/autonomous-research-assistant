import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai.types.responses import Response, ResponseFunctionToolCall

from app.agents.Agent import Agent
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.state.ExecutionState import ExecutionState
from app.tools.ToolBatchExecutor import ToolBatchExecutor


@pytest.fixture
def batch_executor(agent_client: TestClient) -> ToolBatchExecutor:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    return ToolBatchExecutor(app.state.tool_executor)


def make_call(
    call_id: str, name: str = "calculator", arguments: str = '{"expression":"2+2"}'
) -> ToolCall:
    return ToolCall(call_id=call_id, name=name, arguments=arguments)


def success(call: ToolCall) -> ToolResult:
    return ToolResult(call_id=call.call_id, name=call.name, success=True, output="ok")


def test_empty_batch(batch_executor: ToolBatchExecutor) -> None:
    assert asyncio.run(batch_executor.execute_batch([], 2)) == []


@pytest.mark.parametrize("limit", [0, -1])
def test_invalid_concurrency_limit(batch_executor: ToolBatchExecutor, limit: int) -> None:
    with pytest.raises(ValueError, match="must be positive"):
        asyncio.run(batch_executor.execute_batch([], limit))


def test_single_call_and_unknown_tool_use_the_existing_executor(
    batch_executor: ToolBatchExecutor,
) -> None:
    results = asyncio.run(batch_executor.execute_batch([make_call("known")], 2))
    assert len(results) == 1
    assert results[0].success and results[0].output == "4.0"

    results = asyncio.run(batch_executor.execute_batch([make_call("unknown", "unknown")], 2))
    assert results == [
        ToolResult(call_id="unknown", name="unknown", success=False, error="Tool is not registered")
    ]


def test_expected_tool_failure_does_not_interrupt_siblings(
    batch_executor: ToolBatchExecutor,
) -> None:
    calls = [make_call("bad", arguments='{"expression":"1/0"}'), make_call("good")]
    failed, succeeded = asyncio.run(batch_executor.execute_batch(calls, 2))
    assert failed.call_id == "bad" and failed.error == "Tool execution failed"
    assert succeeded.call_id == "good" and succeeded.output == "4.0"


def test_different_compatible_tools_share_a_group_and_reuse_a_permit(
    batch_executor: ToolBatchExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def verify() -> None:
        first_started = asyncio.Event()
        second_started = asyncio.Event()
        waiting_started = asyncio.Event()
        calls = [
            make_call("first", "web_search"),
            make_call("second", "web_fetch"),
            make_call("waiting", "calculator"),
        ]

        async def execute(call: ToolCall) -> ToolResult:
            if call.call_id == "first":
                first_started.set()
                await waiting_started.wait()
            elif call.call_id == "second":
                second_started.set()
                await first_started.wait()
                assert not waiting_started.is_set()
            else:
                assert first_started.is_set() and second_started.is_set()
                waiting_started.set()
            return success(call)

        monkeypatch.setattr(batch_executor.tool_executor, "execute_tool", execute)
        results = await asyncio.wait_for(batch_executor.execute_batch(calls, 2), timeout=2)
        assert [result.call_id for result in results] == ["first", "second", "waiting"]

    asyncio.run(verify())


@pytest.mark.parametrize(("tool_name", "limit"), [("calculator", 1), ("document_generation", 3)])
def test_calls_run_sequentially_at_limit_one_or_when_exclusive(
    batch_executor: ToolBatchExecutor,
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
    limit: int,
) -> None:
    started: list[str] = []
    finished: list[str] = []

    async def execute(call: ToolCall) -> ToolResult:
        assert started == finished
        started.append(call.call_id)
        await asyncio.sleep(0)
        finished.append(call.call_id)
        return success(call)

    monkeypatch.setattr(batch_executor.tool_executor, "execute_tool", execute)
    calls = [make_call("first", tool_name), make_call("second", tool_name)]
    results = asyncio.run(batch_executor.execute_batch(calls, limit))
    assert [result.call_id for result in results] == finished == ["first", "second"]


def test_unexpected_error_cancels_siblings_and_prevents_later_groups(
    batch_executor: ToolBatchExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = RuntimeError("unexpected tool failure")

    async def verify() -> None:
        sibling_started = asyncio.Event()
        sibling_cleaned = asyncio.Event()
        started: list[str] = []

        async def execute(call: ToolCall) -> ToolResult:
            started.append(call.call_id)
            if call.call_id == "sibling":
                sibling_started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    sibling_cleaned.set()
            await sibling_started.wait()
            raise failure

        monkeypatch.setattr(batch_executor.tool_executor, "execute_tool", execute)
        calls = [
            make_call("sibling"),
            make_call("failing"),
            make_call("later", "document_generation"),
        ]
        with pytest.raises(RuntimeError) as error:
            await asyncio.wait_for(batch_executor.execute_batch(calls, 2), timeout=2)

        assert error.value is failure
        assert sibling_cleaned.is_set()
        assert started == ["sibling", "failing"]

    asyncio.run(verify())


def test_parent_cancellation_cleans_up_running_and_waiting_tasks(
    batch_executor: ToolBatchExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def verify() -> None:
        waiting = asyncio.Event()
        active = asyncio.Event()
        started: set[str] = set()
        cleaned: set[str] = set()
        execute_with_semaphore = batch_executor._execute_with_semaphore

        async def track_task(call: ToolCall, semaphore: asyncio.Semaphore) -> ToolResult:
            if call.call_id == "queued":
                assert semaphore.locked()
                waiting.set()
            try:
                return await execute_with_semaphore(call, semaphore)
            finally:
                cleaned.add(call.call_id)

        async def execute(call: ToolCall) -> ToolResult:
            started.add(call.call_id)
            active.set()
            await asyncio.Event().wait()
            return success(call)

        monkeypatch.setattr(batch_executor, "_execute_with_semaphore", track_task)
        monkeypatch.setattr(batch_executor.tool_executor, "execute_tool", execute)
        calls = [make_call("running"), make_call("queued")]
        parent = asyncio.create_task(batch_executor.execute_batch(calls, 1))
        try:
            await asyncio.wait_for(active.wait(), timeout=2)
            await asyncio.wait_for(waiting.wait(), timeout=2)
        finally:
            parent.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(parent, timeout=2)

        assert started == {"running"}
        assert cleaned == {"running", "queued"}

    asyncio.run(verify())


def test_global_agent_timeout_interrupts_the_concurrent_batch(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "timeout_seconds", 0.3)
    started: set[str] = set()
    cleaned: set[str] = set()

    async def execute(call: ToolCall) -> ToolResult:
        started.add(call.call_id)
        try:
            await asyncio.Event().wait()
        finally:
            cleaned.add(call.call_id)
        return success(call)

    monkeypatch.setattr(app.state.tool_executor, "execute_tool", execute)
    output = [
        ResponseFunctionToolCall(
            type="function_call", call_id=call_id, name="calculator", arguments=arguments
        )
        for call_id, arguments in [("one", '{"expression":"1+1"}'), ("two", '{"expression":"2+2"}')]
    ]
    create_response.return_value = completed_response.model_copy(update={"output": output})

    response = agent_client.post("/agent/run", json={"message": "Run two tools."})

    assert response.status_code == 504
    assert response.json() == {"error": "Agent execution timed out."}
    assert started == cleaned == {"one", "two"}


def test_batch_preparation_reserves_repeats_without_mutating_state(
    agent_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_identical_tool_calls", 2)
    agent = Agent(
        llm_client=app.state.llm_client,
        config=app.state.model_config,
        agent_config=app.state.agent_config,
        tool_registry=app.state.tool_registry,
        tool_executor=app.state.tool_executor,
    )
    state = ExecutionState(tool_calls_count=1, tool_call_history={'calculator:{"a":1,"b":2}': 1})
    original = state.model_copy(deep=True)
    calls = [
        make_call("admitted", arguments='{"b":2,"a":1}'),
        make_call("rejected", arguments='{"a": 1, "b": 2}'),
        make_call("different_args", arguments='{"a":1,"b":3}'),
        make_call("different_tool", "web_search", '{"a":1,"b":2}'),
    ]

    batch = agent._prepare_tool_batch(state, calls)

    assert batch.allowed_calls == [calls[0], calls[2], calls[3]]
    assert list(batch.rejected_results) == ["rejected"]
    assert batch.rejected_results["rejected"].call_id == "rejected"
    assert not batch.rejected_results["rejected"].success
    assert batch.repetition_detected
    assert not agent._prepare_tool_batch(state, [calls[2]]).repetition_detected
    assert state == original


def test_fully_rejected_batch_sends_failed_outputs_after_an_expected_tool_error(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_iterations", 4)
    monkeypatch.setattr(app.state.agent_config, "max_tool_calls", 1)
    monkeypatch.setattr(app.state.agent_config, "max_identical_tool_calls", 1)
    timer = Mock(side_effect=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    monkeypatch.setattr("app.agents.Agent.perf_counter", timer)
    execute = AsyncMock(wraps=app.state.tool_executor.execute_tool)
    monkeypatch.setattr(app.state.tool_executor, "execute_tool", execute)
    execute_batch = AsyncMock(wraps=ToolBatchExecutor(app.state.tool_executor).execute_batch)
    monkeypatch.setattr(ToolBatchExecutor, "execute_batch", execute_batch)
    calls = [
        ResponseFunctionToolCall(
            type="function_call",
            call_id=call_id,
            name="calculator",
            arguments='{"expression":"1/0"}',
        )
        for call_id in ("original", "repeat_one", "repeat_two")
    ]
    create_response.side_effect = [
        completed_response.model_copy(update={"output": [calls[0]]}),
        completed_response.model_copy(update={"output": calls[1:]}),
        completed_response,
    ]

    response = agent_client.post("/agent/run", json={"message": "Try division."})

    assert response.status_code == 200
    counts = response.json()["tool_execution_count"]
    assert counts["failed_tools"] == 1
    assert counts["rejected_tools"] == 2
    assert counts["total_tools"] == 3
    execute.assert_awaited_once()
    assert [len(entry.args[0]) for entry in execute_batch.await_args_list] == [1, 0]
    assert response.json()["execution_times"]["tools_execution_time"] == 1.0
    assert timer.call_count == 4
    next_input = create_response.await_args_list[2].kwargs["input"]
    outputs = [item for item in next_input if item.get("type") == "function_call_output"]
    assert [item["call_id"] for item in outputs] == [call.call_id for call in calls]
    assert json.loads(outputs[0]["output"])["error"] == "Tool execution failed"
    for item in outputs[1:]:
        assert "repetition limit reached" in json.loads(item["output"])["error"]
    assert {"role": "developer", "content": Agent.REPETITION_WARNING_PROMPT} in next_input
