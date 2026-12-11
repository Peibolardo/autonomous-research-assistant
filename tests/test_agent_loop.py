import asyncio
import json
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import APIConnectionError
from openai.types.responses import Response, ResponseFunctionToolCall
from openai.types.responses.response import IncompleteDetails

from app.agents.Agent import Agent
from app.client.LLMClient import LLMClient
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.exceptions.custom_exceptions.AgentExceptions import AgentTokenLimitError
from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.infraestructure.SummaryService import SummaryService
from app.infraestructure.TokenEstimator import TokenEstimator
from app.models.llms.LLMResponse import LLMResponse
from app.models.metrics.TokenUsage import TokenUsage
from app.state.AgentState import AgentState
from app.state.ExecutionState import ExecutionState
from app.state.ResearchState import ResearchState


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


def test_agent_seeds_original_request_when_synthesis_is_the_first_call(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_iterations", 1)
    create_response.return_value = completed_response

    response = agent_client.post("/agent/run", json={"message": "Summarize the research."})

    assert response.status_code == 200
    assert response.json()["iterations"] == 1
    assert response.json()["termination_reason"] == "iteration_limit"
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

    execute_loop = AsyncMock(wraps=agent._execute_loop)
    monkeypatch.setattr(agent, "_execute_loop", execute_loop)
    result = asyncio.run(agent.run("First run"))
    next_result = asyncio.run(agent.run("Second run"))

    first_state, second_state = (call.args[0] for call in execute_loop.await_args_list)
    assert first_state.research.request_message == "First run"
    assert second_state.research.request_message == "Second run"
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



@pytest.fixture
def estimate_request(agent_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Mock:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_total_tokens", 220)
    monkeypatch.setattr(app.state.agent_config, "synthesis_token_budget", 60)
    monkeypatch.setattr(app.state.agent_config, "input_safety_margin", 10)
    monkeypatch.setattr(app.state.agent_config, "min_output_tokens", 30)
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
    estimate_request.side_effect = [40, 60, 40]

    first = agent_client.post("/agent/run", json={"message": "Calculate and finish."})
    second = agent_client.post("/agent/run", json={"message": "Start over."})

    assert first.status_code == second.status_code == 200
    assert first.json()["iterations"] == 2
    assert first.json()["usage"]["total_tokens"] == 64
    assert second.json()["iterations"] == 1
    assert [call.kwargs["max_output_tokens"] for call in create_response.await_args_list] == [
        110, 58, 110,
    ]
    second_invocation = create_response.await_args_list[1].kwargs
    _, estimated_input_items, estimated_tools = estimate_request.call_args_list[1].args
    assert estimated_input_items[-1] == {
        "role": "developer",
        "content": Agent.PRE_SYNTHESIS_PROMPT,
    }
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
        completed_response,
    ]
    estimate_request.side_effect = [40, 40, 20]

    response = agent_client.post("/agent/run", json={"message": "Calculate and finish."})

    assert response.status_code == 200
    assert response.json()["termination_reason"] == "token_limit"
    assert response.json()["iterations"] == 2
    assert estimate_request.call_count == 3
    assert create_response.await_count == 2
    execution, synthesis = (call.kwargs for call in create_response.await_args_list)
    assert execution["max_output_tokens"] == 30
    assert execution["tools"]
    assert synthesis["max_output_tokens"] == 78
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
        tool_registry=app.state.tool_registry,
        tool_executor=app.state.tool_executor,
    )
    state = AgentState(
        execution=ExecutionState(iteration=1, usage=TokenUsage(total_tokens=175)),
        research=ResearchState(request_message="Finish the research."),
    )
    estimate_request.return_value = 15

    with pytest.raises(AgentTokenLimitError, match="Insufficient remaining token budget"):
        asyncio.run(agent._synthesize(state, AgentTerminationReason.TOKEN_LIMIT))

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
    monkeypatch.setattr(app.state.tool_executor, "execute_tool", execute)
    incomplete = completed_response.model_copy(update={
        "status": "incomplete",
        "incomplete_details": IncompleteDetails(reason="max_output_tokens"),
        "output": [completed_response.output[0], calculator_call("unfinished", "1+1")],
    })
    create_response.side_effect = [
        incomplete,
        incomplete if synthesis_incomplete else completed_response,
    ]
    estimate_request.side_effect = [40, 30]

    response = agent_client.post("/agent/run", json={"message": "Finish the research."})

    assert create_response.await_count == 2
    execute.assert_not_awaited()
    synthesis = create_response.await_args_list[1].kwargs
    assert synthesis["max_output_tokens"] == 148
    assert len(synthesis["input"]) == 2
    assert synthesis["input"][0] == {"role": "user", "content": "Finish the research."}
    assert synthesis["input"][1]["role"] == "developer"
    if synthesis_incomplete:
        assert response.status_code == 502
        assert response.json() == {"error": "Synthesis response status: incomplete"}
    else:
        assert response.status_code == 200
        assert response.json()["status"] == "partial"
        assert response.json()["termination_reason"] == "token_limit"
        assert response.json()["usage"]["total_tokens"] == 64
        assert response.json()["iterations"] == 2


@pytest.mark.parametrize("provider_failure", [False, True])
def test_agent_compression_keeps_recent_tool_context(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
    provider_failure: bool,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "max_iterations", 4)
    monkeypatch.setattr(app.state.agent_config, "context_compression_threshold", 1)
    monkeypatch.setattr(app.state.agent_config, "recent_iterations_to_preserve", 1)

    older = calculator_call("older", "1 + 1")
    recent = calculator_call("recent", "2 + 2")
    failed_summary = APIConnectionError(
        request=httpx2.Request("POST", "https://api.openai.com/v1/responses")
    )
    create_response.side_effect = [
        completed_response.model_copy(update={"output": [completed_response.output[0], older]}),
        completed_response.model_copy(update={"output": [recent]}),
        failed_summary if provider_failure else completed_response,
        completed_response,
    ]

    response = agent_client.post("/agent/run", json={"message": "Compare the results."})

    assert response.status_code == 200
    assert response.json()["iterations"] == 3
    assert response.json()["usage"]["total_tokens"] == (96 if provider_failure else 128)
    assert create_response.await_count == 4

    summary_request = create_response.await_args_list[2].kwargs
    assert summary_request["instructions"] == SummaryService.SUMMARY_PROMPT
    assert summary_request["tools"] == []
    summary_input = json.loads(summary_request["input"][0]["content"])
    assert summary_input["original_request"] == "Compare the results."
    older_reasoning = summary_input["research_items"][0]
    assert older_reasoning["type"] == "reasoning"
    assert "encrypted_content" not in older_reasoning
    assert summary_input["research_items"][1]["call_id"] == older.call_id

    next_input = create_response.await_args_list[3].kwargs["input"]
    replayed_calls = [
        item["call_id"] for item in next_input if item.get("type") == "function_call"
    ]
    if provider_failure:
        assert replayed_calls == [older.call_id, recent.call_id]
        assert next_input[1]["encrypted_content"] == "encrypted-context"
    else:
        assert replayed_calls == [recent.call_id]
        assert next_input[1]["content"] == "Previous research summary:\nTest answer"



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
        tool_registry=app.state.tool_registry,
        tool_executor=app.state.tool_executor,
    )
    agent.capabilities = agent.capabilities.model_copy(update={"context_window": context_window})
    monkeypatch.setattr(agent.agent_config, "max_total_tokens", remaining_budget + 60 + 40)
    monkeypatch.setattr(agent.agent_config, "min_output_tokens", 20)
    monkeypatch.setattr(agent.agent_config, "summary_max_output_tokens", 30)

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
        research, repetition_detected=True, last_execution_iteration=True, after_compression=True,
    )
    tools = agent.tool_registry.get_definitions()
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

    asyncio.run(agent._trigger_summarization(state, next_context, tools))

    assert estimate_request.call_args_list[0].args == (
        agent.model_config.system_prompt,
        [
            {"role": "user", "content": "Research question"},
            {"role": "assistant", "content": "Previous research summary:\n"},
            {"role": "assistant", "content": "Recent research to keep"},
            {"role": "developer", "content": Agent.REPETITION_WARNING_PROMPT},
            {"role": "developer", "content": Agent.PRE_SYNTHESIS_PROMPT},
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
