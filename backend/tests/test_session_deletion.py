import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
import tiktoken
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from stream_support import answer

from app.agents.Agent import Agent
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.core.dependencies import get_session_service
from app.database.Base import Base
from app.dto.agents.AgentRequest import AgentRequest
from app.dto.agents.AgentResponse import AgentResponse
from app.dto.events.ExecutionEvent import DoneEvent
from app.dto.persistence.SessionDTO import SessionCreate
from app.dto.persistence.SessionUpdateDTO import SessionUpdate
from app.exceptions.custom_exceptions.PersistenceExceptions import SessionNotFoundError
from app.infraestructure.SessionOperationManager import SessionOperationManager
from app.infraestructure.SummaryService import SummaryService
from app.main import app
from app.models.AgentExecution import AgentExecution
from app.models.Artifact import Artifact
from app.models.ExecutionStep import ExecutionStep
from app.models.Session import Session
from app.services.AgentExecutionService import AgentExecutionService
from app.services.AgentService import AgentService
from app.services.ArtifactService import ArtifactService
from app.services.SessionService import SessionService
from app.tools.ToolRegistry import ToolRegistry


@pytest.fixture
def postgres_url() -> str:
    url = os.environ.get("ARA_TEST_DATABASE_URL")
    if url is None:
        pytest.skip(
            "Set ARA_TEST_DATABASE_URL to run against a dedicated PostgreSQL test database."
        )
    return url


@asynccontextmanager
async def database_scope(url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    schema = f"ara_deletion_{uuid4().hex}"
    admin = create_async_engine(url)
    engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
    try:
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        try:
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        finally:
            await admin.dispose()


async def add_execution(
    db: AsyncSession,
    session_id: UUID,
    status: str,
    *references: str,
) -> UUID:
    execution_id = uuid4()
    db.add(
        AgentExecution(
            id=execution_id,
            session_id=session_id,
            status=status,
            request_message="Research",
            model="test-model",
        )
    )
    await db.flush()
    db.add(
        ExecutionStep(
            execution_id=execution_id,
            iteration=1,
            sequence=1,
            step_type="tool_execution",
            status="completed",
            execution_time=0.1,
            started_at=datetime.now(UTC),
        )
    )
    for reference in references:
        db.add(
            Artifact(
                execution_id=execution_id,
                file_path=reference,
                filename=reference,
                artifact_type="markdown",
            )
        )
    return execution_id


def test_delete_endpoint_commits_cascade_before_cleaning_all_session_files(
    postgres_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def verify() -> None:
        async with database_scope(postgres_url) as factory:
            artifacts = ArtifactService(factory, tmp_path)
            sessions = SessionService(
                factory, SessionOperationManager(), artifact_service=artifacts
            )
            target = await sessions.create_session(SessionCreate(title="Delete"))
            keep = await sessions.create_session(SessionCreate(title="Keep"))
            for name in ("completed.md", "failed.md", "running.md", "shared.md", "keep.md"):
                (tmp_path / name).write_text(name, encoding="utf-8")

            async with factory.begin() as db:
                await add_execution(
                    db,
                    target.id,
                    "completed",
                    "completed.md",
                    "missing.md",
                    "shared.md",
                )
                await add_execution(db, target.id, "failed", "failed.md")
                await add_execution(db, target.id, "running", "running.md")
                keep_execution = await add_execution(
                    db, keep.id, "completed", "shared.md", "keep.md"
                )

            remove_files = artifacts.remove_files

            async def check_committed(references: set[str], retained: set[str]) -> None:
                assert references == {
                    "completed.md",
                    "failed.md",
                    "running.md",
                    "missing.md",
                    "shared.md",
                }
                assert (tmp_path / "failed.md").is_file()
                async with factory() as db:
                    assert await db.get(Session, target.id) is None
                    assert set((await db.scalars(select(AgentExecution.id))).all()) == {
                        keep_execution,
                    }
                    assert list((await db.scalars(select(ExecutionStep.execution_id))).all()) == [
                        keep_execution,
                    ]
                    assert set((await db.scalars(select(Artifact.file_path))).all()) == {
                        "shared.md",
                        "keep.md",
                    }
                    assert await db.get(Session, keep.id) is not None
                await remove_files(references, retained)

            cleanup = AsyncMock(side_effect=check_committed)
            monkeypatch.setattr(artifacts, "remove_files", cleanup)
            monkeypatch.setitem(app.dependency_overrides, get_session_service, lambda: sessions)
            async with AsyncClient(
                transport=ASGITransport(app),
                base_url="http://testserver",
            ) as client:
                response = await client.delete(f"/sessions/{target.id}")
                assert response.status_code == 204
                assert response.content == b""
                missing = await client.delete(f"/sessions/{target.id}")
                assert missing.status_code == 404
                assert missing.json() == {"error": "Session not found."}

            cleanup.assert_awaited_once()
            assert {file.name for file in tmp_path.iterdir()} == {"shared.md", "keep.md"}

    asyncio.run(verify())


def test_database_rollback_preserves_artifacts_and_releases_lock(
    postgres_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def verify() -> None:
        async with database_scope(postgres_url) as factory:
            artifacts = ArtifactService(factory, tmp_path)
            manager = SessionOperationManager()
            sessions = SessionService(factory, manager, artifact_service=artifacts)
            session = await sessions.create_session(SessionCreate(title="Keep after rollback"))
            async with factory.begin() as db:
                execution_id = await add_execution(db, session.id, "completed", "report.md")
            report = tmp_path / "report.md"
            report.write_text("Retain me", encoding="utf-8")

            @asynccontextmanager
            async def failing_transaction() -> AsyncIterator[AsyncSession]:
                async with factory.begin() as db:
                    yield db
                    await db.flush()
                    assert await db.get(Session, session.id) is None
                    raise RuntimeError("database transaction failed")

            cleanup = AsyncMock()
            monkeypatch.setattr(artifacts, "remove_files", cleanup)
            with monkeypatch.context() as patch:
                patch.setattr(sessions, "session_factory", Mock(begin=failing_transaction))
                with pytest.raises(RuntimeError, match="database transaction failed"):
                    await sessions.delete_session(session.id)

            cleanup.assert_not_awaited()
            assert report.read_text(encoding="utf-8") == "Retain me"
            assert manager._locks == {}
            assert (await sessions.get_session(session.id)).title == "Keep after rollback"
            async with factory() as db:
                assert await db.get(AgentExecution, execution_id) is not None

    asyncio.run(verify())


def test_artifact_cleanup_keeps_unsafe_and_shared_paths_and_continues_after_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage = tmp_path / "storage"
    storage.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("Outside", encoding="utf-8")
    (storage / "subdir").mkdir()
    for name in ("first.md", "second.md", "shared.md", "absolute.md"):
        (storage / name).write_text(name, encoding="utf-8")
    link = storage / "link.md"
    try:
        link.symlink_to(outside)
    except OSError:
        original_resolve = Path.resolve

        def resolve(path: Path, strict: bool = False) -> Path:
            if path == link:
                return outside
            return original_resolve(path, strict=strict)

        monkeypatch.setattr(Path, "resolve", resolve)

    original_unlink = Path.unlink
    attempted: list[Path] = []

    def fail_first(path: Path, missing_ok: bool = False) -> None:
        attempted.append(path)
        if len(attempted) == 1:
            raise PermissionError("test filesystem failure")
        original_unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", fail_first)
    asyncio.run(
        ArtifactService(Mock(), storage).remove_files(
            {
                "first.md",
                "second.md",
                "shared.md",
                "missing.md",
                "subdir",
                "link.md",
                "../outside.md",
                str(storage / "absolute.md"),
                str(outside),
                r"C:\outside.md",
            },
            {"./shared.md"},
        )
    )

    assert {path.name for path in attempted} == {"first.md", "second.md"}
    assert attempted[0].is_file() and not attempted[1].exists()
    assert outside.is_file()
    assert (storage / "absolute.md").is_file()
    assert (storage / "shared.md").is_file()
    assert (storage / "subdir").is_dir()
    assert "Unable to remove artifact file" in caplog.text
    assert "PermissionError" in caplog.text
    assert "Skipping unsafe artifact cleanup" in caplog.text


def watch_waiters(
    manager: SessionOperationManager,
    monkeypatch: pytest.MonkeyPatch,
) -> asyncio.Queue[UUID]:
    waiting: asyncio.Queue[UUID] = asyncio.Queue()
    operation = manager.operation

    @asynccontextmanager
    async def tracked(session_id: UUID) -> AsyncIterator[None]:
        entry = manager._locks.get(session_id)
        if entry is not None and entry.lock.locked():
            waiting.put_nowait(session_id)
        async with operation(session_id):
            yield

    monkeypatch.setattr(manager, "operation", tracked)
    return waiting


def test_delete_waits_for_research_commit_and_queued_work_rechecks_session(
    postgres_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def verify() -> None:
        async with database_scope(postgres_url) as factory:
            manager = SessionOperationManager()
            waiting = watch_waiters(manager, monkeypatch)
            artifacts = ArtifactService(factory, tmp_path)
            summary = Mock(spec=SummaryService)
            sessions = SessionService(
                factory,
                manager,
                artifact_service=artifacts,
                summary_service=summary,
            )
            target = await sessions.create_session(SessionCreate(title="Research"))
            async with factory.begin() as db:
                await add_execution(db, target.id, "failed", "old.md")
            (tmp_path / "old.md").write_text("Old report", encoding="utf-8")

            executions = AgentExecutionService(factory)
            agent = Mock(spec=Agent)
            agent.agent_config = AgentConfig()
            service = AgentService(
                sessions,
                executions,
                manager,
                ModelConfig(),
                agent,
                ToolRegistry(),
                artifact_service=artifacts,
                session_memory_service=sessions,
            )
            monkeypatch.setattr(sessions, "schedule_summarization", Mock())
            research_started, finish_research = asyncio.Event(), asyncio.Event()
            committing, finish_commit = asyncio.Event(), asyncio.Event()
            cleaning, finish_cleanup = asyncio.Event(), asyncio.Event()
            finalize = AsyncMock(wraps=executions.finalize_execution)
            remove_files = artifacts.remove_files
            persisted = False

            async def run(**_kwargs: object) -> AgentResponse:
                research_started.set()
                await finish_research.wait()
                return answer()

            async def finalize_then_continue(**kwargs: object) -> None:
                nonlocal persisted
                committing.set()
                await finish_commit.wait()
                await finalize(**kwargs)
                persisted = True

            async def clean(references: set[str], retained: set[str]) -> None:
                assert persisted
                cleaning.set()
                await finish_cleanup.wait()
                await remove_files(references, retained)

            agent.run.side_effect = run
            monkeypatch.setattr(executions, "finalize_execution", finalize_then_continue)
            monkeypatch.setattr(artifacts, "remove_files", clean)

            async def research() -> None:
                request = AgentRequest(session_id=target.id, message="Research")
                events = [event async for event in service.execute_session(request)]
                assert isinstance(events[-1], DoneEvent)

            async with asyncio.timeout(5):
                active = asyncio.create_task(research())
                await research_started.wait()
                deletion = asyncio.create_task(sessions.delete_session(target.id))
                assert await waiting.get() == target.id
                finish_research.set()
                await committing.wait()
                assert not deletion.done()
                assert (await sessions.get_session(target.id)).title == "Research"
                finish_commit.set()
                await cleaning.wait()

                queued_run = asyncio.create_task(research())
                assert await waiting.get() == target.id
                queued_summary = asyncio.create_task(
                    sessions.trigger_summarization(target.id, "Later", answer(), []),
                )
                assert await waiting.get() == target.id
                assert not queued_run.done() and not queued_summary.done()

                finish_cleanup.set()
                await asyncio.gather(active, deletion, queued_summary)
                with pytest.raises(SessionNotFoundError):
                    await queued_run

            agent.run.assert_awaited_once()
            finalize.assert_awaited_once()
            summary.summarize_session.assert_not_called()
            assert "Session summary update failed" not in caplog.text
            assert manager._locks == {}
            assert not (tmp_path / "old.md").exists()

    asyncio.run(verify())


def test_rename_and_delete_wait_for_an_active_summary(
    postgres_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tokenizer_encoding: tiktoken.Encoding,
) -> None:
    async def verify() -> None:
        async with database_scope(postgres_url) as factory:
            manager = SessionOperationManager()
            waiting = watch_waiters(manager, monkeypatch)
            summary = Mock(spec=SummaryService)
            summary.model_config = ModelConfig()
            started, release = asyncio.Event(), asyncio.Event()

            async def summarize(*_args: object) -> str:
                started.set()
                await release.wait()
                return "Updated memory"

            summary.summarize_session = AsyncMock(side_effect=summarize)
            service = SessionService(
                factory,
                manager,
                summary_service=summary,
                artifact_service=ArtifactService(factory, tmp_path),
            )
            target = await service.create_session(SessionCreate(title="Old title"))

            async with asyncio.timeout(5):
                summarizing = asyncio.create_task(
                    service.trigger_summarization(target.id, "Research", answer(), []),
                )
                await started.wait()
                renaming = asyncio.create_task(
                    service.update_session(target.id, SessionUpdate(title="New title")),
                )
                assert await waiting.get() == target.id
                deleting = asyncio.create_task(service.delete_session(target.id))
                assert await waiting.get() == target.id
                assert (await service.get_session(target.id)).title == "Old title"
                assert not renaming.done() and not deleting.done()
                release.set()
                await summarizing
                renamed = await renaming
                assert renamed.title == "New title" and renamed.summary == "Updated memory"
                await deleting

            with pytest.raises(SessionNotFoundError):
                await service.get_session(target.id)
            assert manager._locks == {}

    asyncio.run(verify())


def test_cancelled_deletion_finishes_cleanup_before_releasing_lock(
    postgres_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def verify() -> None:
        async with database_scope(postgres_url) as factory:
            manager = SessionOperationManager()
            waiting = watch_waiters(manager, monkeypatch)
            artifacts = ArtifactService(factory, tmp_path)
            service = SessionService(factory, manager, artifact_service=artifacts)
            target = await service.create_session(SessionCreate(title="Research"))
            async with factory.begin() as db:
                await add_execution(db, target.id, "completed", "report.md")
            report = tmp_path / "report.md"
            report.write_text("Delete me", encoding="utf-8")
            cleanup_started, allow_cleanup = asyncio.Event(), asyncio.Event()
            remove_files = artifacts.remove_files

            async def clean(references: set[str], retained: set[str]) -> None:
                cleanup_started.set()
                await allow_cleanup.wait()
                await remove_files(references, retained)

            monkeypatch.setattr(artifacts, "remove_files", clean)
            async with asyncio.timeout(5):
                deletion = asyncio.create_task(service.delete_session(target.id))
                await cleanup_started.wait()
                deletion.cancel()
                retry = asyncio.create_task(service.delete_session(target.id))
                assert await waiting.get() == target.id
                assert report.is_file() and not retry.done()
                allow_cleanup.set()
                with pytest.raises(asyncio.CancelledError):
                    await deletion
                with pytest.raises(SessionNotFoundError):
                    await retry

            assert not report.exists()
            assert manager._locks == {}

    asyncio.run(verify())
