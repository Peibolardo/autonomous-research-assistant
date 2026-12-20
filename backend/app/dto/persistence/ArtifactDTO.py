from uuid import UUID

from pydantic import BaseModel, Field

"""
Describe a generated file by its name, relative storage reference, and type.
The ID is available once the artifact metadata has been persisted.
"""
class ArtifactDTO(BaseModel):

    id: UUID | None = Field(default=None, exclude_if=lambda value: value is None)
    filename: str = Field(min_length=1, max_length=255)
    file_path: str = Field(min_length=1)
    artifact_type: str = Field(min_length=1, max_length=50)
