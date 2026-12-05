from pydantic import BaseModel

"""
Describe the saved document with its generated ID, title, filename, and size
in bytes.
"""
class DocumentGeneratorResult(BaseModel):
    document_id: str
    title: str
    filename: str
    size_bytes: int
