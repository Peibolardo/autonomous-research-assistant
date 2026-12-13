from pydantic import BaseModel, Field

"""
Describe a generated file by its name, storage reference, and type.
"""
class ArtifactDTO(BaseModel):

    filename: str = Field(min_length=1, max_length=255)
    file_path: str = Field(min_length=1)
    artifact_type: str = Field(min_length=1, max_length=50)
