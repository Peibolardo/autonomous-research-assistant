from copy import deepcopy

import pytest
import tiktoken
from openai.types.responses import FunctionToolParam, ResponseInputParam
from pydantic import ValidationError

from app.config.AgentConfig import AgentConfig
from app.infraestructure.TokenEstimator import TokenEstimator
from app.models.metrics.TokenUsage import TokenUsage
from app.policies.AgentExecutionPolicy import AgentExecutionPolicy
from app.state.ExecutionState import ExecutionState


@pytest.mark.parametrize("model", ["gpt-4o", "unsupported-test-model"])
def test_tokenizer_selects_supported_encoding_or_fallback(
    model: str, tokenizer_encoding: tiktoken.Encoding, caplog: pytest.LogCaptureFixture
) -> None:
    estimator = TokenEstimator(model)

    assert estimator.encoding is tokenizer_encoding
    assert ("Using fallback encoding o200k_base" in caplog.text) == (model != "gpt-4o")


@pytest.mark.parametrize(
    ("value", "serialized"),
    [
        ("Hello, world!", "Hello, world!"),
        ({"query": "café"}, '{"query":"café"}'),
        (["café", {"limit": 1}], '["café",{"limit":1}]'),
        ("Text with <|endoftext|> inside.", "Text with <|endoftext|> inside."),
    ],
)
def test_tokenizer_counts_plain_text_and_compact_json(
    value: str | dict[str, str] | list[str | dict[str, int]],
    serialized: str,
    tokenizer_encoding: tiktoken.Encoding,
) -> None:
    estimator = TokenEstimator("gpt-4o")

    assert estimator.count_tokens(value) == len(tokenizer_encoding.encode_ordinary(serialized))


def test_tokenizer_estimates_request_without_counting_encrypted_reasoning(
    tokenizer_encoding: tiktoken.Encoding,
) -> None:
    estimator = TokenEstimator("gpt-4o")
    instructions = "Summarize your findings."
    user_item = {"role": "user", "content": "Hello."}
    reasoning_item = {"type": "reasoning", "id": "rs_test", "summary": []}
    items: ResponseInputParam = [
        {"role": "user", "content": "Hello."},
        {"type": "reasoning", "id": "rs_test", "summary": [], "encrypted_content": "ciphertext"},
    ]
    tools: list[FunctionToolParam] = [
        {"type": "function", "name": "search", "parameters": {}, "strict": True},
    ]
    original_items = deepcopy(items)
    expected_input = estimator.count_tokens([user_item, reasoning_item])

    assert estimator.estimate_input_items_tokens([]) == 0
    assert estimator.estimate_tool_tokens([]) == 0
    assert estimator.estimate_input_items_tokens(items) == expected_input
    assert estimator.estimate_request_tokens(instructions, items, tools) == (
        estimator.count_tokens(instructions) + expected_input + estimator.count_tokens(tools)
    )
    assert items == original_items


@pytest.mark.parametrize(
    ("usage", "execution_budget", "synthesis_budget"),
    [(None, 80, 100), (25, 55, 75), (80, 0, 20), (100, -20, 0), (105, -25, -5)],
)
def test_remaining_budgets(
    usage: int | None, execution_budget: int, synthesis_budget: int
) -> None:
    policy = AgentExecutionPolicy(AgentConfig.model_validate({
        "MAX_AGENT_TOKENS": 100,
        "SYNTHEZISE_TOKENS": 20,
    }))
    state = ExecutionState(usage=TokenUsage(total_tokens=usage) if usage is not None else None)

    assert policy.get_remaining_execution_budget(state) == execution_budget
    assert policy.get_remaining_synthesis_budget(state) == synthesis_budget


@pytest.mark.parametrize(
    ("remaining", "window", "limit", "margin", "available"),
    [
        (85, 200, 100, 5, 50),
        (200, 85, 100, 5, 50),
        (200, 200, 40, 5, 40),
        (85, 85, 50, 5, 50),
        (85, 200, 100, 0, 55),
        (50, 200, 100, 5, 15),
        (35, 200, 100, 5, 0),
        (34, 200, 100, 5, -1),
        (200, 34, 100, 5, -1),
    ],
)
def test_output_allocation_respects_budget_context_and_model_limit(
    remaining: int, window: int, limit: int, margin: int, available: int
) -> None:
    policy = AgentExecutionPolicy(AgentConfig(input_safety_margin=margin, min_output_tokens=15))

    assert policy.calculate_available_output_tokens(remaining, 30, window, limit) == available


@pytest.mark.parametrize("setting", ["min_output_tokens", "input_safety_margin"])
def test_budget_settings_reject_invalid_values(setting: str) -> None:
    with pytest.raises(ValidationError, match=setting):
        AgentConfig.model_validate({setting: -1})



def test_preventive_compression_includes_the_exact_threshold_and_stops_at_attempt_limit() -> None:
    config = AgentConfig(context_compression_threshold=100, max_context_compressions=2)
    policy = AgentExecutionPolicy(config)

    assert not policy.should_summary_context(ExecutionState(), 99)
    assert policy.should_summary_context(ExecutionState(context_compressions=1), 100)
    assert not policy.should_summary_context(ExecutionState(context_compressions=2), 100)
