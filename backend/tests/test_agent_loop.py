import asyncio
import json
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import APIConnectionError
from openai.types.responses import Response, ResponseFunctionToolCall
from openai.types.responses.response import IncompleteDetails
from stream_support import done_payload, error_payload, stream_events, synthesis_response

from app.agents.Agent import Agent
from app.client.LLMClient import LLMClient
from app.dto.llms.LLMResponse import LLMResponse
from app.dto.llms.SynthesisResult import SynthesisResult
from app.dto.metrics.TokenUsage import TokenUsage
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.exceptions.custom_exceptions.AgentExceptions import AgentTokenLimitError
from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.infraestructure.PublisherService import PublisherService
from app.infraestructure.SummaryService import SummaryService
from app.infraestructure.TokenEstimator import TokenEstimator
from app.state.AgentState import AgentState
from app.state.ExecutionState import ExecutionState
from app.state.ResearchState import ResearchState
from app.tools.ToolBatchExecutor import ToolBatchExecutor
from app.tools.ToolExecutor import ToolExecutor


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
    monkeypatch.setattr(ToolExecutor, "execute_tool", execute_tool)

    first = calculator_call("first", "1 + 2")
    failed = calculator_call("failed", "1 / 0")
    dependent = calculator_call("dependent", "3.0 + 4")
    reasoning = completed_response.output[0]
    create_response.side_effect = [
        completed_response.model_copy(update={"output": [reasoning, first, failed]}),
        completed_response.model_copy(update={"output": [dependent]}),
        synthesis_response(completed_response),
    ]

    response = agent_client.post("/agent/run", json={"message": "Calculate and recover."})

    assert response.status_code == 200
    payload = done_payload(response)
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
        output = json.loads(item["output"])
        assert output.pop("truncated") is False
        assert output == expected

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

    async def successful_tool(call: ToolCall, _max_tool_output_tokens: int) -> ToolResult:
        return ToolResult(call_id=call.call_id, name=call.name, success=True, output="2.0")

    execute_tool = AsyncMock(side_effect=successful_tool)
    monkeypatch.setattr(ToolExecutor, "execute_tool", execute_tool)
    calls = [calculator_call(f"call_{number}", "1+1") for number in range(1, 3)]
    create_response.side_effect = [
        *(completed_response.model_copy(update={"output": [call]}) for call in calls),
        synthesis_response(completed_response),
    ]

    response = agent_client.post("/agent/run", json={"message": "Run tools repeatedly."})

    assert response.status_code == 200
    assert done_payload(response)["status"] == "partial"
    assert done_payload(response)["termination_reason"] == "iteration_limit"
    assert done_payload(response)["iterations"] == 3
    assert create_response.await_args_list[-1].kwargs["tools"] == []
    assert create_response.await_count == 3
    assert [entry.args[0].call_id for entry in execute_tool.await_args_list] == [
        call.call_id for call in calls
    ]
    assert "Agent reached its iteration limit of 2" in caplog.text


def test_agent_seeds_original_request_when_synthesis_is_the_first_call(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_iterations", 1)
    create_response.return_value = synthesis_response(completed_response)

    response = agent_client.post("/agent/run", json={"message": "Summarize the research."})

    assert response.status_code == 200
    assert done_payload(response)["iterations"] == 1
    assert done_payload(response)["termination_reason"] == "iteration_limit"
    invocation = create_response.await_args_list[0].kwargs
    user_items = [item for item in invocation["input"] if item.get("role") == "user"]
    assert user_items == [{"role": "user", "content": "Summarize the research."}]
    assert invocation["tools"] == []
    create_response.assert_awaited_once()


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
    synthesis = final.model_copy(update={"output_text": SynthesisResult(
        deliverable_type="response", title=None, content=final.output_text, summary=None,
    ).model_dump_json()})
    client.generate.side_effect = [
        first, middle, synthesis, final.model_copy(update={"usage": None}),
    ]

    async def successful_tool(call: ToolCall, _max_tool_output_tokens: int) -> ToolResult:
        return ToolResult(call_id=call.call_id, name=call.name, success=True, output="ok")

    monkeypatch.setattr(
        ToolExecutor, "execute_tool", AsyncMock(side_effect=successful_tool)
    )
    agent = Agent(
        llm_client=client,
        config=app.state.model_config,
        agent_config=app.state.agent_config,
        mcp_client=app.state.mcp_client,
    )

    execute_loop = AsyncMock(wraps=agent._execute_loop)
    monkeypatch.setattr(agent, "_execute_loop", execute_loop)
    first_id, second_id = uuid4(), uuid4()
    result = asyncio.run(agent.run(PublisherService(), first_id, "First run", tool_registry=app.state.tool_registry))
    next_result = asyncio.run(agent.run(PublisherService(), second_id, "Second run", tool_registry=app.state.tool_registry))

    first_state, second_state = (call.args[0] for call in execute_loop.await_args_list)
    assert first_state.execution.execution_id == first_id
    assert second_state.execution.execution_id == second_id
    assert first_state.research.request_message == "First run"
    assert second_state.research.request_message == "Second run"
    assert first_state.research.execution_history
    assert second_state.research.execution_history == []
    execution_request = client.generate.await_args_list[1].args[0]
    assert {"role": "developer", "content": Agent.PRE_SYNTHESIS_PROMPT} in execution_request.input
    assert all(item.get("role") != "developer" for item in first_state.research.execution_history)
    for attempt in client.generate.await_args_list[:3]:
        user_items = [item for item in attempt.args[0].input if item.get("role") == "user"]
        assert user_items == [{"role": "user", "content": "First run"}]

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
    assert next_request.input[0] == {"role": "user", "content": "Second run"}
    assert next_request.input[1]["role"] == "developer"
    assert "- Research iteration: 1 of 2." in next_request.input[1]["content"]


def test_agent_blocks_equivalent_tool_call_and_warns_on_next_turn(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_identical_tool_calls", 1)
    monkeypatch.setattr(app.state.agent_config, "max_tool_calls", 2)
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
    counts = done_payload(response)["tool_execution_count"]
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



@pytest.fixture
def estimate_request(agent_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Mock:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_total_tokens", 220)
    monkeypatch.setattr(app.state.agent_config, "synthesis_token_budget", 60)
    monkeypatch.setattr(app.state.agent_config, "input_safety_margin", 10)
    monkeypatch.setattr(app.state.agent_config, "min_output_tokens", 30)
    count_tokens = TokenEstimator.count_tokens
    schema = SynthesisResult.model_json_schema()

    def count_with_fixed_schema(
        estimator: TokenEstimator, value: str | dict[str, object] | list[object],
    ) -> int:
        return 12 if value == schema else count_tokens(estimator, value)

    monkeypatch.setattr(TokenEstimator, "count_tokens", count_with_fixed_schema)
    estimate = Mock()
    monkeypatch.setattr(TokenEstimator, "estimate_request_tokens", estimate)
    return estimate


def test_agent_reduces_output_allocation_as_usage_accumulates(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    estimate_request: Mock,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    shared_config = app.state.model_config
    original_config = shared_config.model_dump()
    first_output = [completed_response.output[0], calculator_call("one", "1 + 1")]
    create_response.side_effect = [
        completed_response.model_copy(update={"output": first_output}),
        completed_response,
        completed_response,
    ]
    estimate_request.side_effect = [40, 40, 60, 60, 40, 40]

    first = agent_client.post("/agent/run", json={"message": "Calculate and finish."})
    second = agent_client.post("/agent/run", json={"message": "Start over."})

    assert first.status_code == second.status_code == 200
    assert done_payload(first)["iterations"] == 2
    assert done_payload(first)["usage"]["total_tokens"] == 64
    assert done_payload(second)["iterations"] == 1
    assert [call.kwargs["max_output_tokens"] for call in create_response.await_args_list] == [
        110, 58, 110,
    ]
    second_invocation = create_response.await_args_list[1].kwargs
    _, estimated_input_items, estimated_tools = estimate_request.call_args_list[3].args
    assert {"role": "developer", "content": Agent.PRE_SYNTHESIS_PROMPT} in estimated_input_items
    assert "- Research iteration: 2 of 2." in estimated_input_items[-1]["content"]
    assert "- Remaining tool calls: 19." in estimated_input_items[-1]["content"]
    assert second_invocation["input"][-1] == estimated_input_items[-1]
    assert second_invocation["input"][1]["encrypted_content"] == "encrypted-context"
    assert estimated_tools == second_invocation["tools"]
    assert shared_config.model_dump() == original_config


def test_agent_skips_rejected_execution_turn_and_uses_full_synthesis_budget(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    estimate_request: Mock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_total_tokens", 140)
    create_response.side_effect = [
        completed_response.model_copy(update={"output": [calculator_call("one", "1 + 1")]}),
        synthesis_response(completed_response),
    ]
    estimate_request.side_effect = [40, 40, 40, 100, 40, 20]

    response = agent_client.post("/agent/run", json={"message": "Calculate and finish."})

    assert response.status_code == 200
    assert done_payload(response)["termination_reason"] == "token_limit"
    assert done_payload(response)["iterations"] == 2
    assert estimate_request.call_count == 6
    assert create_response.await_count == 2
    execution, synthesis = (call.kwargs for call in create_response.await_args_list)
    assert execution["max_output_tokens"] == 30
    assert execution["tools"]
    assert synthesis["max_output_tokens"] == 66
    assert synthesis["tools"] == []
    _, synthesis_items, synthesis_tools = estimate_request.call_args.args
    assert synthesis_tools == []
    assert synthesis_items[-1]["content"].startswith(Agent.SYNTHESIS_PROMPT)
    assert synthesis["input"][-1] == synthesis_items[-1]
    assert all(item.get("content") != Agent.PRE_SYNTHESIS_PROMPT for item in synthesis_items)


def test_rejected_synthesis_does_not_invoke_provider_or_increment_iteration(
    agent_client: TestClient,
    create_response: AsyncMock,
    estimate_request: Mock,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    agent = Agent(
        llm_client=app.state.llm_client,
        config=app.state.model_config,
        agent_config=app.state.agent_config,
        mcp_client=app.state.mcp_client,
    )
    state = AgentState(
        execution=ExecutionState(iteration=1, usage=TokenUsage(total_tokens=175)),
        research=ResearchState(request_message="Finish the research."),
    )
    estimate_request.return_value = 15

    with pytest.raises(AgentTokenLimitError, match="Insufficient remaining token budget"):
        asyncio.run(agent._synthesize(
            state, AgentTerminationReason.TOKEN_LIMIT, PublisherService(), Mock(spec=ToolBatchExecutor),
        ))

    assert state.execution.iteration == 1
    create_response.assert_not_awaited()


@pytest.mark.parametrize("synthesis_incomplete", [False, True])
def test_agent_synthesizes_after_limited_response_without_replaying_partial_output(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    estimate_request: Mock,
    monkeypatch: pytest.MonkeyPatch,
    synthesis_incomplete: bool,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    execute = AsyncMock()
    monkeypatch.setattr(ToolExecutor, "execute_tool", execute)
    incomplete = completed_response.model_copy(update={
        "status": "incomplete",
        "incomplete_details": IncompleteDetails(reason="max_output_tokens"),
        "output": [completed_response.output[0], calculator_call("unfinished", "1+1")],
    })
    create_response.side_effect = [
        incomplete,
        incomplete if synthesis_incomplete else synthesis_response(completed_response),
    ]
    estimate_request.side_effect = [40, 40, 30]

    response = agent_client.post("/agent/run", json={"message": "Finish the research."})

    assert create_response.await_count == 2
    execute.assert_not_awaited()
    synthesis = create_response.await_args_list[1].kwargs
    assert synthesis["max_output_tokens"] == 136
    assert len(synthesis["input"]) == 2
    assert synthesis["input"][0] == {"role": "user", "content": "Finish the research."}
    assert synthesis["input"][1]["role"] == "developer"
    if synthesis_incomplete:
        terminal = error_payload(response)
        assert terminal["error"] == "Invalid synthesis response."
        assert terminal["termination_reason"] == "llm_failure"
    else:
        assert response.status_code == 200
        assert done_payload(response)["status"] == "partial"
        assert done_payload(response)["termination_reason"] == "token_limit"
        assert done_payload(response)["usage"]["total_tokens"] == 64
        assert done_payload(response)["iterations"] == 2


@pytest.mark.parametrize(
    ("case", "settings"),
    [
        ("compressed", {}),
        ("provider_failure", {}),
        ("below_threshold", {"context_compression_threshold": 1_000_000}),
        ("no_older_items", {"recent_iterations_to_preserve": 2}),
        ("max_attempts", {"max_context_compressions": 0}),
    ],
)
def test_agent_compression_keeps_recent_tool_context(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    settings: dict[str, int],
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_iterations", 4)
    monkeypatch.setattr(app.state.agent_config, "context_compression_threshold", 1_000_000)
    monkeypatch.setattr(app.state.agent_config, "recent_iterations_to_preserve", 1)
    for setting, value in settings.items():
        monkeypatch.setattr(app.state.agent_config, setting, value)

    calculator = app.state.tool_registry.get_tool("calculator")
    monkeypatch.setattr(calculator, "execute", AsyncMock(side_effect=["2" * 2500, "4.0"]))
    estimate = Mock(wraps=TokenEstimator.estimate_request_tokens)

    def estimate_tokens(estimator: TokenEstimator, *args: object) -> int:
        return estimate(estimator, *args)

    monkeypatch.setattr(TokenEstimator, "estimate_request_tokens", estimate_tokens)
    older = calculator_call("older", "1 + 1")
    recent = calculator_call("recent", "2 + 2")
    failed_summary = APIConnectionError(
        request=httpx2.Request("POST", "https://api.openai.com/v1/responses")
    )
    model_responses: list[Response | Exception] = [
        completed_response.model_copy(update={"output": [completed_response.output[0], older]}),
        completed_response.model_copy(update={"output": [recent]}),
    ]
    attempted = case in {"compressed", "provider_failure"}
    if attempted:
        model_responses.append(failed_summary if case == "provider_failure" else completed_response)
    responses = iter([*model_responses, completed_response])

    async def generate(**_kwargs: object) -> Response:
        if attempted and create_response.await_count == 2:
            monkeypatch.setattr(app.state.agent_config, "context_compression_threshold", 1000)
        outcome = next(responses)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    create_response.side_effect = generate

    response = agent_client.post("/agent/run", json={"message": "Compare the results."})

    assert response.status_code == 200
    assert done_payload(response)["iterations"] == 3
    assert done_payload(response)["usage"]["total_tokens"] == (128 if case == "compressed" else 96)
    assert create_response.await_count == (4 if attempted else 3)
    prompts = [call.kwargs["instructions"] for call in create_response.await_args_list]
    default_prompt = app.state.model_config.system_prompt
    assert prompts == [default_prompt, default_prompt] + (
        [SummaryService.SUMMARY_PROMPT] if attempted else []
    ) + [default_prompt]

    compression_events = [
        item for item in stream_events(response) if item.get("step_type") == "context_compression"
    ]
    expected_outcome = "context_compressed" if case == "compressed" else "llm_error"
    assert [item["type"] for item in compression_events] == (
        ["llm_started", expected_outcome] if attempted else []
    )
    if attempted:
        assert compression_events[0]["step_id"] == compression_events[1]["step_id"]
        summary_request = create_response.await_args_list[2].kwargs
        assert summary_request["tools"] == []
        summary_input = json.loads(summary_request["input"][0]["content"])
        assert summary_input["original_request"] == "Compare the results."
        older_reasoning = summary_input["research_items"][0]
        assert older_reasoning["type"] == "reasoning"
        assert "encrypted_content" not in older_reasoning
        assert summary_input["research_items"][1]["call_id"] == older.call_id
        assert any(
            call.args[1] == SummaryService.SUMMARY_PROMPT for call in estimate.call_args_list
        )

    final_request = create_response.await_args_list[-1].kwargs
    next_input = final_request["input"]
    _, estimated_prompt, estimated_input, estimated_tools = estimate.call_args_list[-1].args
    assert estimated_prompt == default_prompt
    assert estimated_tools == final_request["tools"]
    assert estimated_input[-1] == next_input[-1]
    replayed_calls = [
        item["call_id"] for item in next_input if item.get("type") == "function_call"
    ]
    if case != "compressed":
        assert replayed_calls == [older.call_id, recent.call_id]
        assert next_input[1]["encrypted_content"] == "encrypted-context"
    else:
        assert replayed_calls == [recent.call_id]
        assert next_input[1]["content"] == (
            "Previous research summary from the actual execution:\nTest answer"
        )
        assert estimated_input == next_input



@pytest.mark.parametrize(
    ("remaining_budget", "context_window", "provider_limit", "expected_summary_limit"),
    [
        (220, 500, 256, 20),
        (219, 500, 256, None),
        (220, 139, 256, None),
        (220, 500, 19, None),
    ],
)
def test_compression_reserves_next_research_invocation(
    agent_client: TestClient,
    estimate_request: Mock,
    monkeypatch: pytest.MonkeyPatch,
    remaining_budget: int,
    context_window: int,
    provider_limit: int,
    expected_summary_limit: int | None,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    agent = Agent(
        llm_client=app.state.llm_client,
        config=app.state.model_config.model_copy(update={"max_output_tokens": provider_limit}),
        agent_config=app.state.agent_config,
        mcp_client=app.state.mcp_client,
    )
    agent.capabilities = agent.capabilities.model_copy(update={"context_window": context_window})
    monkeypatch.setattr(agent.agent_config, "max_total_tokens", remaining_budget + 60 + 40)
    monkeypatch.setattr(agent.agent_config, "min_output_tokens", 20)
    monkeypatch.setattr(agent.agent_config, "execution_summary_max_output_tokens", 30)

    research = ResearchState(
        request_message="Research question", summary="Prior summary to replace",
    )
    research.register_iteration([{"role": "assistant", "content": "Older research to replace"}], 1)
    research.register_iteration([{"role": "assistant", "content": "Recent research to keep"}], 1)
    state = AgentState(
        execution=ExecutionState(usage=TokenUsage(total_tokens=40)),
        research=research,
    )
    original_research = research.model_dump()
    summary_context = agent.summary_service.build_context(research)
    next_context = agent._build_research_context(
        state, repetition_detected=True, last_execution_iteration=True, after_compression=True,
    )
    tools = app.state.tool_registry.get_definitions()
    assert tools
    estimate_request.side_effect = [80, 50]
    summarize = AsyncMock(return_value=LLMResponse(
        id="summary",
        model=agent.model_config.model,
        status="completed",
        output_text="Brief",
        output_items=[],
        usage=None,
    ))
    monkeypatch.setattr(agent.summary_service, "summarize", summarize)

    execution_budget = agent.execution_policy.get_remaining_execution_budget(state.execution)
    asyncio.run(agent._trigger_summarization(
        state, next_context, tools, execution_budget, PublisherService(),
    ))

    assert estimate_request.call_args_list[0].args == (
        agent.model_config.system_prompt,
        [
            {"role": "user", "content": "Research question"},
            {
                "role": "assistant",
                "content": "Previous research summary from the actual execution:\n",
            },
            {"role": "assistant", "content": "Recent research to keep"},
            {"role": "developer", "content": Agent.REPETITION_WARNING_PROMPT},
            {"role": "developer", "content": Agent.PRE_SYNTHESIS_PROMPT},
            {"role": "developer", "content": agent._build_execution_state_context(state.execution)},
        ],
        tools,
    )
    if expected_summary_limit is None:
        summarize.assert_not_awaited()
        assert state.execution.context_compressions == 0
        assert research.model_dump() == original_research
    else:
        # Reserve 80 input + 30 summary + 10 margin + 20 output for research.
        # The summarizer then has 80 tokens: 50 input + 10 margin + 20 output.
        summarize.assert_awaited_once_with(summary_context, expected_summary_limit)
        assert state.execution.context_compressions == 1
        assert research.summary == "Brief"



@pytest.fixture
def compression_agent(
    agent_client: TestClient, estimate_request: Mock, monkeypatch: pytest.MonkeyPatch,
) -> tuple[Agent, Mock]:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    client = Mock(spec=LLMClient)
    agent = Agent(
        llm_client=client,
        config=app.state.model_config,
        agent_config=app.state.agent_config,
        mcp_client=app.state.mcp_client,
    )
    monkeypatch.setattr(agent.agent_config, "min_output_tokens", 20)
    monkeypatch.setattr(agent.agent_config, "execution_summary_max_output_tokens", 30)
    return agent, client


@pytest.fixture
def compression_state() -> AgentState:
    research = ResearchState(request_message="Original question", summary="Prior summary")
    research.register_iteration([{"role": "assistant", "content": "Older research to replace"}], 1)
    research.register_iteration([{"role": "assistant", "content": "Recent research to keep"}], 1)
    return AgentState(
        execution=ExecutionState(iteration=1, usage=TokenUsage(total_tokens=40)),
        research=research,
    )


@pytest.mark.parametrize(
    ("case", "input_estimates", "expected_limits"),
    [
        ("affordable", [113], [25]),
        ("recovered", [135, 28, 25, 33], [25, 50]),
        ("failed_summary", [135, 28, 25, 135], [25]),
        ("still_unaffordable", [135, 28, 25, 76], [25]),
        ("insufficient_reservation", [135, 40, 25, 135], []),
        ("max_attempts", [135], []),
        ("no_older_items", [135], []),
    ],
)
def test_synthesis_recovery_reserves_and_rechecks_actual_capacity(
    compression_agent: tuple[Agent, Mock],
    compression_state: AgentState,
    estimate_request: Mock,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    input_estimates: list[int],
    expected_limits: list[int],
) -> None:
    agent, client = compression_agent
    state = compression_state
    total_budget = 194 if case == "insufficient_reservation" else 200
    monkeypatch.setattr(agent.agent_config, "max_total_tokens", total_budget)
    monkeypatch.setattr(agent.agent_config, "context_compression_threshold", 1_000_000)
    if case == "max_attempts":
        state.execution.context_compressions = agent.agent_config.max_context_compressions
    if case == "no_older_items":
        state.research.unsummarized_items.clear()
    previous_attempts = state.execution.context_compressions
    original_research = state.research.model_dump()
    estimate_request.side_effect = input_estimates
    reason = AgentTerminationReason.ITERATION_LIMIT
    final = LLMResponse(
        id="final",
        model=agent.model_config.model,
        status="completed",
        output_text=SynthesisResult(
            deliverable_type="response", title=None, content="Final synthesis", summary=None,
        ).model_dump_json(),
        output_items=[],
        usage=TokenUsage(total_tokens=32),
        execution_time=0.75,
    )
    summary = final.model_copy(update={
        "status": "incomplete" if case == "failed_summary" else "completed",
        "output_text": "Brief",
        "usage": TokenUsage(total_tokens=55),
        "execution_time": 0.25,
    })
    client.generate.side_effect = [final] if case == "affordable" else [summary, final]

    executor = Mock(spec=ToolBatchExecutor)
    if case in {"affordable", "recovered"}:
        result = asyncio.run(agent._synthesize(state, reason, PublisherService(), executor))
        assert result == final.model_copy(update={"output_text": "Final synthesis"})
        assert state.execution.iteration == 2
    else:
        with pytest.raises(AgentTokenLimitError, match="Insufficient remaining token budget"):
            asyncio.run(agent._synthesize(state, reason, PublisherService(), executor))
        assert state.execution.iteration == 1

    requests = [call.args[0] for call in client.generate.await_args_list]
    assert [request.max_output_tokens for request in requests] == expected_limits
    assert all(request.tools == [] for request in requests)
    assert estimate_request.call_count == len(input_estimates)
    attempted = case in {"recovered", "failed_summary", "still_unaffordable"}
    assert state.execution.context_compressions == previous_attempts + int(attempted)
    if case in {"recovered", "still_unaffordable"}:
        assert state.research.summary == "Brief"
    else:
        assert state.research.model_dump() == original_research

    if attempted:
        assert requests[0].specific_system_prompt == SummaryService.SUMMARY_PROMPT
        assert estimate_request.call_args_list[2].args[0] == SummaryService.SUMMARY_PROMPT
        _, projected_input, projected_tools = estimate_request.call_args_list[1].args
        assert projected_tools == []
        assert projected_input[1]["content"] == (
            "Previous research summary from the actual execution:\n"
        )
        assert projected_input[-1]["content"].endswith("Termination reason: iteration_limit")
    if case == "recovered":
        assert requests[1].specific_system_prompt is None
        assert requests[1].input == [
            {"role": "user", "content": "Original question"},
            {
                "role": "assistant",
                "content": "Previous research summary from the actual execution:\nBrief",
            },
            {"role": "assistant", "content": "Recent research to keep"},
            {"role": "developer", "content": f"{Agent.SYNTHESIS_PROMPT}\n"
             "Termination reason: iteration_limit"},
        ]
        assert state.execution.usage == TokenUsage(total_tokens=127)
        assert state.execution.execution_times.llm_execution_time == 1.0


@pytest.mark.parametrize("failure", [
    "incomplete", "failed", "empty", "tool_calls", "no_reduction", "summary_prefix",
    "token_limit", "cancelled", "timeout",
])
def test_unsuccessful_compression_preserves_research_and_counts_attempt(
    compression_agent: tuple[Agent, Mock],
    compression_state: AgentState,
    estimate_request: Mock,
    failure: str,
) -> None:
    agent, client = compression_agent
    state = compression_state
    if failure == "summary_prefix":
        state.research.summary = ""
    original_research = state.research.model_dump()
    estimate_request.return_value = 15
    response = LLMResponse(
        id="summary",
        model=agent.model_config.model,
        status=failure if failure in {"incomplete", "failed"} else "completed",
        output_text={
            "empty": " ",
            "no_reduction": "x" * 1000,
            "summary_prefix": "x" * 50,
        }.get(failure, "Brief"),
        output_items=[],
        usage=TokenUsage(total_tokens=220 if failure == "token_limit" else 32),
        execution_time=0.25,
        tool_calls=(
            [ToolCall(call_id="unexpected", name="calculator", arguments="{}")]
            if failure == "tool_calls"
            else []
        ),
    )
    client.generate.return_value = response
    propagated = {
        "token_limit": AgentTokenLimitError,
        "cancelled": asyncio.CancelledError,
        "timeout": TimeoutError,
    }
    if failure in {"cancelled", "timeout"}:
        client.generate.side_effect = propagated[failure]()

    next_context = state.research.build_context(after_compression=True)
    remaining_budget = agent.execution_policy.get_remaining_execution_budget(state.execution)
    compression = agent._trigger_summarization(
        state, next_context, [], remaining_budget, PublisherService(),
    )
    if failure in propagated:
        with pytest.raises(propagated[failure]):
            asyncio.run(compression)
    else:
        asyncio.run(compression)

    client.generate.assert_awaited_once()
    assert state.research.model_dump() == original_research
    assert state.execution.context_compressions == 1
    assert state.execution.iteration == 1
    if failure not in {"cancelled", "timeout"}:
        assert state.execution.usage is not None
        assert response.usage is not None
        assert state.execution.usage.total_tokens == 40 + response.usage.total_tokens
        assert state.execution.execution_times.llm_execution_time == 0.25

@pytest.mark.parametrize("case", ["compressed", "unaffordable", "invalid_summary"])
def test_preventive_compression_releases_oversized_context_and_preserves_small_recent_items(
    compression_agent: tuple[Agent, Mock],
    estimate_request: Mock,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    agent, client = compression_agent
    monkeypatch.setattr(agent.agent_config, "context_compression_threshold", 300)
    state = AgentState(
        execution=ExecutionState(iteration=2, usage=TokenUsage(total_tokens=40)),
        research=ResearchState(request_message="Original question"),
    )
    state.research.register_iteration([{"role": "assistant", "content": "x" * 800}], 2)
    state.research.register_iteration([{"role": "assistant", "content": "Keep these notes"}], 2)
    original = state.research.model_dump()
    estimate_request.return_value = 10
    client.generate.return_value = LLMResponse(
        id="summary", model=agent.model_config.model, status="completed",
        output_text="" if case == "invalid_summary" else "Brief", output_items=[], usage=None,
    )

    asyncio.run(agent._maybe_compress_context(
        state, False, False, [], 40 if case == "unaffordable" else 140, 50, PublisherService(),
    ))

    if case == "unaffordable":
        client.generate.assert_not_awaited()
        assert state.execution.context_compressions == 0
    else:
        client.generate.assert_awaited_once()
        assert state.execution.context_compressions == 1
        request = client.generate.await_args_list[0].args[0]
        summary_input = json.loads(request.input[0]["content"])
        assert summary_input["research_items"] == [{"role": "assistant", "content": "x" * 800}]

    if case == "compressed":
        assert state.research.summary == "Brief"
        assert state.research.unsummarized_items == []
        assert state.research.recent_iterations == [
            [{"role": "assistant", "content": "Keep these notes"}],
        ]
        assert state.research.execution_history == original["execution_history"]
    else:
        assert state.research.model_dump() == original


@pytest.mark.parametrize("remaining", [0, 1])
def test_evaluation_skips_when_remaining_research_budget_cannot_fit(
    compression_agent: tuple[Agent, Mock], remaining: int,
) -> None:
    agent, client = compression_agent
    state = AgentState(
        execution=ExecutionState(iteration=1, usage=TokenUsage(total_tokens=160 - remaining)),
        research=ResearchState(
            request_message="Research question", latest_artifact_content="# Findings",
        ),
    )
    publisher = PublisherService()

    async def evaluate() -> list[str]:
        assert await agent._trigger_evaluation(state, publisher) is None
        await publisher.close()
        return [event.type.value async for event in publisher.subscribe()]

    assert asyncio.run(evaluate()) == (["llm_started", "llm_error"] if remaining else [])
    client.generate.assert_not_awaited()
    assert state.execution.usage is not None
    assert state.execution.usage.total_tokens == 160 - remaining
    assert state.execution.evaluation_executions == []


@pytest.mark.parametrize("total_budget", [99, 100])
def test_synthesis_charges_schema_tokens_at_minimum_output_boundary(
    compression_agent: tuple[Agent, Mock],
    estimate_request: Mock,
    monkeypatch: pytest.MonkeyPatch,
    total_budget: int,
) -> None:
    agent, client = compression_agent
    monkeypatch.setattr(agent.agent_config, "max_total_tokens", total_budget)
    monkeypatch.setattr(agent.agent_config, "min_output_tokens", 30)
    estimate_request.return_value = 8
    state = AgentState(
        execution=ExecutionState(usage=TokenUsage(total_tokens=40)),
        research=ResearchState(request_message="Research question"),
    )
    client.generate.return_value = LLMResponse(
        id="synthesis", model=agent.model_config.model, status="completed",
        output_items=[], usage=None,
        output_text=SynthesisResult(
            deliverable_type="response", title=None, content="Final answer", summary=None,
        ).model_dump_json(),
    )
    reason = AgentTerminationReason.TOKEN_LIMIT
    executor = Mock(spec=ToolBatchExecutor)
    if total_budget == 99:
        with pytest.raises(AgentTokenLimitError, match="Insufficient remaining token budget"):
            asyncio.run(agent._synthesize(state, reason, PublisherService(), executor))
        client.generate.assert_not_awaited()
    else:
        asyncio.run(agent._synthesize(state, reason, PublisherService(), executor))
        client.generate.assert_awaited_once()
        # 100 total - 40 spent - 8 prompt - 10 safety margin - 12 schema = 30 output.
        assert client.generate.await_args_list[0].args[0].max_output_tokens == 30
