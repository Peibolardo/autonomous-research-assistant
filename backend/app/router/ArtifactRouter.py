from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from app.core.dependencies import get_artifact_service
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.services.ArtifactService import ArtifactService

router = APIRouter(prefix="/artifacts", tags=["Artifacts"])


"""
Return the metadata for a generated artifact.
"""
@router.get("/{artifact_id}", response_model=ArtifactDTO)
async def get_artifact(
    artifact_id: UUID,
    service: Annotated[ArtifactService, Depends(get_artifact_service)],
) -> ArtifactDTO:
    return await service.get_artifact(artifact_id)


"""
Download a generated file using the stored filename.
"""
@router.get(
    "/{artifact_id}/download",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                "text/markdown": {"schema": {"type": "string", "format": "binary"}},
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}},
            },
        },
    },
)

async def download_artifact(
    artifact_id: UUID,
    service: Annotated[ArtifactService, Depends(get_artifact_service)],
) -> FileResponse:
    artifact, path = await service.get_download(artifact_id)
    media_type = (
        "text/markdown" if artifact.artifact_type == "markdown" else "application/octet-stream"
    )
    return FileResponse(path, filename=artifact.filename, media_type=media_type)
