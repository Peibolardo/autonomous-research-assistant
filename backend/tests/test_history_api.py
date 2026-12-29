from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_database, get_session_operation_manager
from app.infraestructure.SessionOperationManager import SessionOperationManager
from app.main import app
from app.models.AgentExecution import AgentExecution
from app.models.Artifact import Artifact
from app.models.ExecutionStep import ExecutionStep
from app.models.Session import Session
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)

SESSION_ID = uuid4()
EXECUTION_ID = uuid4()
ARTIFACT_ID = uuid4()
FIRST_STEP_ID = uuid4()


@pytest.fixture
def history_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> Iterator[tuple[TestClient, MagicMock, Artifact]]:
    storage = tmp_path / "storage"
    storage.mkdir()
    (storage / "report.md").write_text("# Report", encoding="utf-8")
    monkeypatch.setattr(DocumentGeneratorTool, "STORAGE_DIR", storage)
    now = datetime.now(UTC)
    session = Session(id=SESSION_ID, title="Research", created_at=now, updated_at=now)
    older_session = Session(
        id=uuid4(), title="Earlier", created_at=now, updated_at=now - timedelta(days=1),
    )
    execution = AgentExecution(
        id=EXECUTION_ID, session_id=SESSION_ID, request_message="Research question",
        final_response="Report ready", model="test-model", status="completed",
        termination_reason="natural_completion", iterations=1, context_compressions=0,
        tool_calls_count=1, token_usage={"total_tokens": 10}, execution_times={},
        tool_execution_count={"successful_tools": 1}, created_at=now, completed_at=now,
    )
    older_execution = AgentExecution(
        id=uuid4(), session_id=SESSION_ID, request_message="Earlier research",
        model="test-model", status="completed", iterations=0, context_compressions=0,
        tool_calls_count=0, token_usage={}, execution_times={}, tool_execution_count={},
        created_at=now - timedelta(days=1), completed_at=now - timedelta(days=1),
    )
    first = ExecutionStep(
        id=FIRST_STEP_ID, execution_id=EXECUTION_ID, iteration=1, sequence=1,
        step_type="tool_execution", status="completed", execution_time=3, started_at=now,
    )
    second = ExecutionStep(
        id=uuid4(), execution_id=EXECUTION_ID, iteration=1, sequence=2,
        step_type="tool_execution", status="completed", execution_time=0.1, started_at=now,
    )
    artifact = Artifact(
        id=ARTIFACT_ID, execution_id=EXECUTION_ID, filename="Report.md",
        file_path="report.md", artifact_type="markdown", created_at=now,
    )
    records = {
        (Session, SESSION_ID): session,
        (AgentExecution, EXECUTION_ID): execution,
        (Artifact, ARTIFACT_ID): artifact,
    }
    query_rows = {
        Session: ("sessions.updated_at DESC", [session, older_session]),
        AgentExecution: ("agent_executions.created_at DESC", [execution, older_execution]),
        ExecutionStep: ("execution_steps.sequence", [first, second]),
        Artifact: ("artifacts.created_at DESC", [artifact]),
    }

    def rows_for(statement: object) -> Mock:
        query = str(statement)
        for model, (ordering, rows) in query_rows.items():
            if f"FROM {model.__tablename__}" in query:
                assert f"ORDER BY {ordering}" in query
                if model is not Session:
                    assert "WHERE" in query
                result = Mock()
                result.all.return_value = rows
                return result
        raise AssertionError(f"Unexpected history query: {query}")

    db = MagicMock(spec=AsyncSession)
    db.get.side_effect = lambda model, key: records.get((model, key))
    db.scalars.side_effect = rows_for
    factory = MagicMock()
    factory.return_value.__aenter__.return_value = db
    database = SimpleNamespace(session_factory=factory)
    monkeypatch.setitem(app.dependency_overrides, get_database, lambda: database)
    manager = SessionOperationManager()
    monkeypatch.setitem(app.dependency_overrides, get_session_operation_manager, lambda: manager)

    # Exercise the registered app without starting external clients.
    client = TestClient(app)
    try:
        yield client, db, artifact
    finally:
        client.close()


def test_history_routes_return_ordered_records_and_live_ids(
    history_client: tuple[TestClient, MagicMock, Artifact],
) -> None:
    client, _, _ = history_client
    schema = client.get("/openapi.json").json()["paths"]
    routes = (
        "/sessions", "/sessions/{session_id}", "/sessions/{session_id}/executions",
        "/executions/{execution_id}", "/executions/{execution_id}/steps",
        "/executions/{execution_id}/artifacts", "/artifacts/{artifact_id}",
        "/artifacts/{artifact_id}/download",
    )
    assert all("get" in schema[path] for path in routes)

    def get(path: str) -> Any:
        response = client.get(path)
        assert response.status_code == 200
        return response.json()

    assert [row["title"] for row in client.get("/sessions").json()] == ["Research", "Earlier"]
    assert get(f"/sessions/{SESSION_ID}")["id"] == str(SESSION_ID)
    executions = get(f"/sessions/{SESSION_ID}/executions")
    assert [row["request_message"] for row in executions] == [
        "Research question", "Earlier research",
    ]
    execution = get(f"/executions/{EXECUTION_ID}")
    assert execution["final_response"] == "Report ready"
    assert execution["token_usage"]["total_tokens"] == 10
    steps = get(f"/executions/{EXECUTION_ID}/steps")
    assert [row["sequence"] for row in steps] == [1, 2]
    assert steps[0]["step_id"] == str(FIRST_STEP_ID)
    artifact = get(f"/artifacts/{ARTIFACT_ID}")
    assert artifact["id"] == str(ARTIFACT_ID)
    assert artifact["file_path"] == "report.md"
    assert get(f"/executions/{EXECUTION_ID}/artifacts") == [artifact]


@pytest.mark.parametrize("route", [
    "/sessions/{id}", "/sessions/{id}/executions", "/executions/{id}",
    "/executions/{id}/steps", "/executions/{id}/artifacts",
    "/artifacts/{id}", "/artifacts/{id}/download",
])
def test_history_routes_return_not_found_for_unknown_records(
    history_client: tuple[TestClient, MagicMock, Artifact], route: str,
) -> None:
    client, _, _ = history_client
    assert client.get(route.format(id=uuid4())).status_code == 404


def test_artifact_download_uses_stored_filename_and_one_lookup(
    history_client: tuple[TestClient, MagicMock, Artifact],
) -> None:
    client, db, _ = history_client
    response = client.get(f"/artifacts/{ARTIFACT_ID}/download")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["content-disposition"] == 'attachment; filename="Report.md"'
    assert response.text == "# Report"
    db.get.assert_awaited_once_with(Artifact, ARTIFACT_ID)


@pytest.mark.parametrize(
    "reference", ["../outside.md", r"C:\outside.md", "missing.md", "subfolder"],
)
def test_artifact_download_rejects_unsafe_or_unavailable_files(
    history_client: tuple[TestClient, MagicMock, Artifact], tmp_path: Path, reference: str,
) -> None:
    client, _, artifact = history_client
    (tmp_path / "outside.md").write_text("Private", encoding="utf-8")
    (tmp_path / "storage" / "subfolder").mkdir()
    artifact.file_path = reference

    response = client.get(f"/artifacts/{ARTIFACT_ID}/download")

    assert response.status_code == 404
    assert response.json() == {"error": "Artifact file not found."}


def test_artifact_download_rejects_a_link_outside_storage(
    history_client: tuple[TestClient, MagicMock, Artifact],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _, artifact = history_client
    target = tmp_path / "outside.md"
    target.write_text("Private", encoding="utf-8")
    link = tmp_path / "storage" / "link.md"
    try:
        link.symlink_to(target)
    except OSError:
        original_resolve = Path.resolve

        def resolve_path(path: Path, strict: bool = False) -> Path:
            if path == link:
                return target
            return original_resolve(path, strict=strict)

        monkeypatch.setattr(Path, "resolve", resolve_path)
    artifact.file_path = "link.md"
    assert client.get(f"/artifacts/{ARTIFACT_ID}/download").status_code == 404



def test_artifact_metadata_rejects_an_absolute_storage_reference(
    history_client: tuple[TestClient, MagicMock, Artifact], tmp_path: Path,
) -> None:
    client, _, artifact = history_client
    artifact.file_path = str(tmp_path / "storage" / "report.md")

    for path in (f"/artifacts/{ARTIFACT_ID}", f"/executions/{EXECUTION_ID}/artifacts"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.json() == {"error": "Artifact file not found."}



@pytest.mark.parametrize("path", [
    "/sessions/not-a-uuid/executions", "/executions/not-a-uuid/steps",
    "/artifacts/not-a-uuid/download",
])
def test_history_rejects_invalid_uuid_before_querying(
    history_client: tuple[TestClient, MagicMock, Artifact], path: str,
) -> None:
    client, db, _ = history_client
    assert client.get(path).status_code == 422
    db.get.assert_not_awaited()
    db.scalars.assert_not_awaited()
