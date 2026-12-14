import asyncio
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
Read persisted artifact metadata and locate local downloads.
"""
class ArtifactService:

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
