from uuid import UUID

from pydantic import AliasChoices, AwareDatetime, BaseModel, Field, JsonValue, NonNegativeInt

from app.dto.metrics.TokenUsage import TokenUsage
from app.enums.ExecutionStepStatus import ExecutionStepStatus
from app.enums.ExecutionStepType import ExecutionStepType

"""
Describe a finished operation. The step ID matches its live event.
Sequence orders steps across the entire execution.
"""
class ExecutionStepDTO(BaseModel):

    step_id: UUID = Field(validation_alias=AliasChoices("step_id", "id"))
    iteration: NonNegativeInt
    sequence: NonNegativeInt
    step_type: ExecutionStepType
    status: ExecutionStepStatus
    input_data: dict[str, JsonValue] | None = None
    output_data: dict[str, JsonValue] | None = None
    token_usage: TokenUsage | None = None
    execution_time: float = Field(ge=0)
    started_at: AwareDatetime
