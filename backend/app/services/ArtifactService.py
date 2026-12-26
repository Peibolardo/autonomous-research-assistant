import asyncio
import logging
from pathlib import Path, PureWindowsPath
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.exceptions.custom_exceptions.PersistenceExceptions import (
    ArtifactFileNotFoundError,
    ArtifactNotFoundError,
)
from app.mappers.PersistenceMappers import PersistenceMappers
from app.repositories.ArtifactRepository import ArtifactRepository

"""
Read artifact metadata and manage local files for downloads and cleanup.
"""
class ArtifactService:

    logger = logging.getLogger(__name__)

    """
    Use the shared session factory and the document generator's storage directory.
    """
    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession], storage_dir: Path,
    ) -> None:
        self.session_factory = session_factory
        self.storage_dir = storage_dir

    """
    Retrieve the metadata for an artifact without loading its execution.
    """
    async def get_artifact(self, artifact_id: UUID) -> ArtifactDTO:
        async with self.session_factory() as db:
            artifact = await ArtifactRepository(db).find_by_id(artifact_id)
            if artifact is None:
                raise ArtifactNotFoundError("Artifact not found.")

            return PersistenceMappers.to_artifact_dto(artifact)

    """
    Retrieve recent artifacts associated with a research session.
    """
    async def get_recent_artifacts_by_session_id(self, session_id: UUID, limit: int) -> list[ArtifactDTO]:
        async with self.session_factory() as db:
                    artifact_list = await ArtifactRepository(db).find_recent_by_session_id(session_id, limit)
                    if artifact_list is None:
                        raise ArtifactNotFoundError("Artifact not found.")

                    return [
                        PersistenceMappers.to_artifact_dto(artifact)
                        for artifact in artifact_list
                    ]


    """
    Look up the artifact once and resolve its file after closing the read session.
    """
    async def get_download(self, artifact_id: UUID) -> tuple[ArtifactDTO, Path]:
        artifact = await self.get_artifact(artifact_id)
        path = await asyncio.to_thread(self._resolve_file, artifact.file_path)
        return artifact, path

    """
    Follow filesystem links and require a regular file inside the storage directory.
    """
    def _resolve_file(self, reference: str) -> Path:
        try:
            root = self.storage_dir.resolve(strict=True)
            relative_path = PureWindowsPath(reference).as_posix()
            path = (root / relative_path).resolve(strict=True)
            if path.is_relative_to(root) and path.is_file():
                return path
        except (OSError, ValueError, RuntimeError) as exc:
            raise ArtifactFileNotFoundError("Artifact file not found.") from exc

        raise ArtifactFileNotFoundError("Artifact file not found.")

    """
    Read an artifact's UTF-8 content from the verified storage path.
    """
    async def read_artifact_content(self, artifact: ArtifactDTO) -> str:

        file_path = self._resolve_file(artifact.file_path)

        return await asyncio.to_thread(
            file_path.read_text,
            encoding="utf-8",
        )

    """
    Remove unreferenced artifacts after the caller commits its database changes.
    Cleanup is best effort. A file that cannot be removed may remain on disk.
    """
    async def remove_files(self, references: set[str], retained_references: set[str]) -> None:
        await asyncio.to_thread(self._remove_files, references, retained_references)

    """
    Resolve retained references before cleanup so aliases protect the same file.
    Refuse to unlink symlinks or files reached through a symlink.
    """
    def _remove_files(self, references: set[str], retained_references: set[str]) -> None:
        try:
            root = self.storage_dir.resolve(strict=True)
        except FileNotFoundError:
            return
        except (OSError, ValueError, RuntimeError) as exc:
            self.logger.warning(
                "Unable to resolve artifact storage | error=%s", type(exc).__name__,
            )
            return

        retained_paths: set[Path] = set()
        for reference in retained_references:
            try:
                retained_paths.add(self._resolve_file(reference))
            except ArtifactFileNotFoundError:
                continue

        for reference in references - retained_references:
            relative = PureWindowsPath(reference)
            if (
                relative.drive or relative.root or not relative.parts
                or ".." in relative.parts or ":" in reference or "\0" in reference
            ):
                self.logger.warning("Skipping unsafe artifact cleanup reference")
                continue

            try:
                candidate = root.joinpath(*relative.parts)
                path = candidate.resolve(strict=True)
                if path != candidate or not path.is_relative_to(root) or not path.is_file():
                    self.logger.warning(
                        "Skipping unsafe artifact cleanup | reference=%r", reference,
                    )
                    continue

                if path not in retained_paths:
                    path.unlink(missing_ok=True)
            except FileNotFoundError:
                continue
            except (OSError, ValueError, RuntimeError) as exc:
                self.logger.warning(
                    "Unable to remove artifact file | reference=%r | error=%s",
                    reference,
                    type(exc).__name__,
                )
