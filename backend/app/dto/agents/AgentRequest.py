from uuid import UUID

from pydantic import AliasChoices, BaseModel, Field

"""
Carry the user message and optionally identify an existing research session.
"""
class AgentRequest(BaseModel):

    message: str = Field(min_length=1)

    session_id: UUID | None = Field(
        default=None,
        validation_alias=AliasChoices("session_id", "sessionId"),
    )
