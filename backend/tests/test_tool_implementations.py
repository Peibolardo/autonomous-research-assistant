import asyncio
import json
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tavily.errors import TimeoutError as TavilyTimeoutError
from tavily.errors import UsageLimitExceededError

from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.tools.ToolExecutor import ToolExecutor

SOURCE_URL = "https://example.com/report"
SEARCH_ARGUMENTS = {"query": "renewable energy", "max_results": 2}


@pytest.fixture
def tool_executor(agent_client: TestClient) -> ToolExecutor:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    executor = app.state.tool_executor
    assert isinstance(executor, ToolExecutor)
    return executor


def run_tool(
    executor: ToolExecutor, name: str, arguments: dict[str, object], max_output_tokens: int = 4000,
) -> ToolResult:
    call = ToolCall(call_id="call-implementation", name=name, arguments=json.dumps(arguments))
    return asyncio.run(executor.execute_tool(call, max_output_tokens))


def test_calculator_returns_text(tool_executor: ToolExecutor) -> None:
    result = run_tool(tool_executor, "calculator", {"expression": "sqrt(81) + 2 ** 3"})

    assert result.execution_time is not None and result.execution_time >= 0
    assert result == ToolResult(
        call_id="call-implementation",
        name="calculator",
        success=True,
        output="17.0",
        original_output_tokens=tool_executor.estimator.count_tokens("17.0"),
        output_tokens=tool_executor.estimator.count_tokens("17.0"),
        execution_time=result.execution_time,
    )


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("calculator", {"expression": ""}),
        ("web_search", {"query": "energy", "max_results": 11}),
        ("web_fetch", {"url": "ftp://example.com/report"}),
        ("document_generation", {"title": "Report", "content": ""}),
    ],
)
def test_tool_rejects_invalid_parameters(
    tool_executor: ToolExecutor,
    tavily_client: MagicMock,
    tmp_path: Path,
    name: str,
    arguments: dict[str, object],
) -> None:
    result = run_tool(tool_executor, name, arguments)

    assert result == ToolResult(
        call_id="call-implementation", name=name, success=False, error="Invalid tool arguments"
    )
    tavily_client.search.assert_not_awaited()
    tavily_client.extract.assert_not_awaited()
    assert not (tmp_path / "storage").exists()


def test_calculator_reports_arithmetic_failure(tool_executor: ToolExecutor) -> None:
    result = run_tool(tool_executor, "calculator", {"expression": "1 / 0"})

    assert result.error == "Tool execution failed"


def test_web_search_maps_results(tool_executor: ToolExecutor, tavily_client: MagicMock) -> None:
    tavily_client.search.return_value = {
        "results": [
            {"title": "Résumé", "url": SOURCE_URL, "content": "Relevant findings", "score": 0.9},
            {"title": "Other source", "url": "https://example.org", "content": "Further reading"},
        ]
    }

    result = run_tool(tool_executor, "web_search", SEARCH_ARGUMENTS)

    assert result.success and result.output is not None
    assert json.loads(result.output) == {
        "query": "renewable energy",
        "results": [
            {"title": "Résumé", "url": SOURCE_URL, "snippet": "Relevant findings"},
            {"title": "Other source", "url": "https://example.org", "snippet": "Further reading"},
        ],
    }
    tavily_client.search.assert_awaited_once_with(
        query="renewable energy",
        max_results=2,
        search_depth="basic",
        include_answer=False,
        include_raw_content=False,
        timeout=30,
    )


@pytest.mark.parametrize(("length", "truncated"), [(20_000, False), (20_001, True)])
def test_web_fetch_serializes_markdown(
    tool_executor: ToolExecutor, tavily_client: MagicMock, length: int, truncated: bool
) -> None:
    markdown = "é" * length
    tavily_client.extract.return_value = {"results": [{"url": SOURCE_URL, "raw_content": markdown}]}

    # Keep the executor cap above the web fetch character limit for this test.
    result = run_tool(tool_executor, "web_fetch", {"url": SOURCE_URL}, max_output_tokens=50_000)

    assert result.success and result.output is not None
    assert json.loads(result.output) == {
        "url": SOURCE_URL,
        "content": markdown[:20_000],
        "truncated": truncated,
    }
    tavily_client.extract.assert_awaited_once_with(
        urls=[SOURCE_URL],
        extract_depth="basic",
        format="markdown",
        include_images=False,
        timeout=30,
    )


@pytest.mark.parametrize(
    ("name", "method", "arguments", "error"),
    [
        ("web_search", "search", SEARCH_ARGUMENTS, UsageLimitExceededError("provider quota")),
        ("web_fetch", "extract", {"url": SOURCE_URL}, TavilyTimeoutError(30)),
    ],
)
def test_tavily_error_becomes_failed_tool_result(
    tool_executor: ToolExecutor,
    tavily_client: MagicMock,
    name: str,
    method: str,
    arguments: dict[str, object],
    error: Exception,
) -> None:
    request = getattr(tavily_client, method)
    request.side_effect = error

    result = run_tool(tool_executor, name, arguments)

    assert result.error == "Tool execution failed"
    request.assert_awaited_once()


@pytest.mark.parametrize(
    "results", [[], [{"url": SOURCE_URL, "raw_content": " \t"}]], ids=["empty", "blank"]
)
def test_web_fetch_reports_unreadable_page(
    tool_executor: ToolExecutor, tavily_client: MagicMock, results: list[dict[str, str]]
) -> None:
    tavily_client.extract.return_value = {"results": results}

    result = run_tool(tool_executor, "web_fetch", {"url": SOURCE_URL})

    assert result.error == "Tool execution failed"


def test_document_generator_saves_markdown(tool_executor: ToolExecutor, tmp_path: Path) -> None:
    markdown = f"# Résumé\n\n[Source]({SOURCE_URL})\n"

    result = run_tool(
        tool_executor, "document_generation", {"title": "Research summary", "content": markdown}
    )

    assert result.success and result.output is not None
    payload = json.loads(result.output)
    document_id = UUID(payload["document_id"])
    path = tmp_path / "storage" / f"{document_id}.md"
    assert path.read_text(encoding="utf-8") == markdown
    assert payload == {
        "document_id": str(document_id),
        "title": "Research summary",
        "filename": path.name,
        "size_bytes": path.stat().st_size,
    }


def test_document_generator_reports_storage_failure(
    tool_executor: ToolExecutor, tmp_path: Path
) -> None:
    blocked_path = tmp_path / "storage"
    blocked_path.write_text("existing file", encoding="utf-8")

    result = run_tool(
        tool_executor, "document_generation", {"title": "Report", "content": "Findings"}
    )

    assert result.error == "Tool execution failed"
    assert blocked_path.read_text(encoding="utf-8") == "existing file"

def test_web_fetch_records_token_counts_before_and_after_the_individual_limit(
    tool_executor: ToolExecutor, tavily_client: MagicMock,
) -> None:
    raw_content = "Long source passage. " * 120
    tavily_client.extract.return_value = {
        "results": [{"url": SOURCE_URL, "raw_content": raw_content}],
    }
    full = run_tool(tool_executor, "web_fetch", {"url": SOURCE_URL}, max_output_tokens=10_000)
    capped = run_tool(tool_executor, "web_fetch", {"url": SOURCE_URL}, max_output_tokens=200)

    assert full.success and full.output is not None
    assert capped.success and capped.output is not None
    estimator = tool_executor.estimator
    assert full.original_output_tokens == full.output_tokens == estimator.count_tokens(full.output)
    assert capped.original_output_tokens == full.original_output_tokens
    assert capped.output_tokens == estimator.count_tokens(capped.output) <= 200
    assert capped.truncated is True
    payload = json.loads(capped.output)
    assert payload["url"] == SOURCE_URL
    assert payload["content"] and raw_content.startswith(payload["content"])
