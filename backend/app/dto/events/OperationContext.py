from uuid import UUID

from pydantic import BaseModel, ConfigDict, NonNegativeInt

"""
DTO to pass the fundamental information to publish events
"""
class OperationContext(BaseModel):

    model_config = ConfigDict(frozen=True)

    execution_id: UUID
    step_id: UUID
    iteration: NonNegativeInt
    sequence: NonNegativeInt