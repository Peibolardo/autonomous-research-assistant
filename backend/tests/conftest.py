import os
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock
from uuid import uuid4

import pytest
import tiktoken
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from openai.types.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from tavily import AsyncTavilyClient

from app.core import lifespan
from app.core.dependencies import (
    get_agent_execution_service,
    get_artifact_service,
    get_session_service,
)
from app.database.Database import Database
from app.infraestructure.TokenEstimator import TokenEstimator
from app.main import app
from app.services.ArtifactService import ArtifactService
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)


@pytest.fixture
def postgres_url() -> str:
    url = os.environ.get("ARA_TEST_DATABASE_URL")
    if url is None:
        pytest.skip(
            "Set ARA_TEST_DATABASE_URL to run against a dedicated PostgreSQL test database."
        )
    return url


@pytest.fixture
def create_response() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def sdk_client(create_response: AsyncMock) -> SimpleNamespace:
    return SimpleNamespace(responses=SimpleNamespace(create=create_response))


@pytest.fixture
def tavily_client() -> MagicMock:
    client = MagicMock(spec=AsyncTavilyClient)
    client.__aenter__.return_value = client
    return client


@pytest.fixture
def tokenizer_encoding(monkeypatch: pytest.MonkeyPatch) -> tiktoken.Encoding:
    encoding = tiktoken.Encoding(
        name="o200k_base",
        pat_str=r"(?s).",
        mergeable_ranks={bytes([value]): value for value in range(256)},
        special_tokens={"<|endoftext|>": 256},
    )

    # Keep tokenizer setup offline while retaining real model lookup and tokenization.
    monkeypatch.setitem(tiktoken.registry.ENCODINGS, encoding.name, encoding)
    return encoding


@pytest.fixture
def tool_estimator(tokenizer_encoding: tiktoken.Encoding) -> TokenEstimator:
    return TokenEstimator("gpt-6-luna")


@pytest.fixture
def agent_client(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    sdk_client: SimpleNamespace,
    tavily_client: MagicMock,
    tokenizer_encoding: tiktoken.Encoding,
) -> Iterator[TestClient]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "unused-test-key")
    monkeypatch.setenv("TAVILY_API_KEY", "unused-tavily-test-key")
    monkeypatch.setenv("OPENAI_TIMEOUT", "12")
    monkeypatch.setenv("OPENAI_MAX_RETRIES", "0")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-6-luna")
    monkeypatch.setenv("SYSTEM_PROMPT", "Summarize the findings.")
    monkeypatch.setenv("MAX_OUTPUT_TOKENS", "256")
    monkeypatch.setenv("REASONING_EFFORT", "low")
    monkeypatch.setenv("MAX_AGENT_ITERATIONS", "3")
    monkeypatch.setenv("MIN_OUTPUT_TOKENS", "16")
    database_url = "postgresql+asyncpg://test:test@localhost/test"
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("MCP_ENCRYPTION_KEY", Fernet.generate_key().decode())
    database = MagicMock(spec=Database)
    database.session_factory = MagicMock()
    mcp_settings_db = MagicMock(spec=AsyncSession)
    mcp_settings = Mock()
    mcp_settings.all.return_value = []
    mcp_settings_db.scalars.return_value = mcp_settings
    database.session_factory.begin.return_value.__aenter__.return_value = mcp_settings_db
    # Exercise the real SSE orchestration while keeping persistence outside these agent tests.
    session_service = SimpleNamespace(
        get_session=AsyncMock(side_effect=lambda session_id: SimpleNamespace(id=session_id, summary=None)),
        resolve_session=AsyncMock(
            side_effect=lambda *_args, **_kwargs: SimpleNamespace(id=uuid4(), summary=None),
        ),
    )
    execution_service = SimpleNamespace(
        start_execution=AsyncMock(side_effect=lambda *_: uuid4()),
        finalize_execution=AsyncMock(),
        fail_execution=AsyncMock(),
    )
    monkeypatch.setitem(app.dependency_overrides, get_session_service, lambda: session_service)
    monkeypatch.setitem(
        app.dependency_overrides, get_agent_execution_service, lambda: execution_service,
    )

    artifact_service = Mock(spec=ArtifactService)
    artifact_service.get_recent_artifacts_by_session_id.return_value = []
    monkeypatch.setitem(app.dependency_overrides, get_artifact_service, lambda: artifact_service)

    database_factory = MagicMock(return_value=database)
    monkeypatch.setattr(lifespan, "Database", database_factory)

    sdk_context = MagicMock()
    sdk_context.__aenter__.return_value = sdk_client
    sdk_factory = MagicMock(return_value=sdk_context)
    monkeypatch.setattr(lifespan, "AsyncOpenAI", sdk_factory)
    tavily_factory = MagicMock(return_value=tavily_client)
    monkeypatch.setattr(lifespan, "AsyncTavilyClient", tavily_factory)
    monkeypatch.setattr(DocumentGeneratorTool, "STORAGE_DIR", tmp_path / "storage")

    with TestClient(app) as client:
        database_factory.assert_called_once_with(database_url)
        database.check_connection.assert_awaited_once()
        assert app.state.database is database
        sdk_factory.assert_called_once_with(api_key="unused-test-key", timeout=12.0, max_retries=0)
        sdk_context.__aenter__.assert_awaited_once()
        tavily_factory.assert_called_once_with(api_key="unused-tavily-test-key")
        tavily_client.__aenter__.assert_awaited_once()
        # Agent-loop tests assert provider call counts independently of session memory.
        monkeypatch.setattr(app.state.session_memory_service, "schedule_summarization", Mock())
        yield client

    database.close.assert_awaited_once()
    sdk_context.__aexit__.assert_awaited_once()
    tavily_client.__aexit__.assert_awaited_once_with(None, None, None)


@pytest.fixture
def completed_response() -> Response:
    return Response.model_validate(
        {
            "id": "resp_test",
            "model": "gpt-6-luna",
            "object": "response",
            "created_at": 0.0,
            "status": "completed",
            "parallel_tool_calls": False,
            "tool_choice": "none",
            "tools": [],
            "output": [
                {
                    "type": "reasoning",
                    "id": "rs_test",
                    "summary": [],
                    "encrypted_content": "encrypted-context",
                },
                {
                    "type": "message",
                    "id": "msg_test",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": "Test answer", "annotations": []}],
                },
            ],
            "usage": {
                "input_tokens": 20,
                "output_tokens": 12,
                "total_tokens": 32,
                "input_tokens_details": {"cached_tokens": 8, "cache_write_tokens": 0},
                "output_tokens_details": {"reasoning_tokens": 4},
            },
        }
    )
