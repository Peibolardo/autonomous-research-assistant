from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

"""
Supply the user-facing title for a new research session.
"""
class SessionCreate(BaseModel):

    title: str = Field(min_length=1, max_length=255)


"""
Expose the stored session metadata without loading its execution history.
"""
class SessionDTO(BaseModel):

    id: UUID
    title: str
    summary: str | None
    created_at: datetime
    updated_at: datetime
