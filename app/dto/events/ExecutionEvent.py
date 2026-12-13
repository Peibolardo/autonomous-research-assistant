from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, NonNegativeInt

from app.dto.agents.AgentResponse import AgentResponse
from app.dto.metrics.TokenUsage import TokenUsage
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.enums.ExecutionStatus import ExecutionStatus
from app.enums.ExecutionStepStatus import ExecutionStepStatus
from app.enums.ExecutionStepType import ExecutionStepType

"""
Timestamp a domain event independently of its eventual transport.
"""
class Event(BaseModel):

    timestamp: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))


class MetadataEvent(Event):

    type: Literal["metadata"] = "metadata"
    session_id: UUID
    execution_id: UUID


class IterationStartedEvent(Event):

    type: Literal["iteration_started"] = "iteration_started"
    iteration: NonNegativeInt


"""
Correlate the start and outcome of an operation by ID and execution-wide sequence.
"""
class OperationEvent(Event):

    iteration: NonNegativeInt
    sequence: NonNegativeInt
    operation_id: str


"""
Carry operation timing once per finished operation for step collection.
"""
class FinishedOperationEvent(OperationEvent):

    started_at: AwareDatetime
    execution_time: float = Field(ge=0)


type ModelStepType = Literal[
    ExecutionStepType.LLM_INVOCATION,
    ExecutionStepType.CONTEXT_COMPRESSION,
    ExecutionStepType.SYNTHESIS,
]


class LLMStartedEvent(OperationEvent):

    type: Literal["llm_started"] = "llm_started"
    step_type: ModelStepType = ExecutionStepType.LLM_INVOCATION


class LLMCompletedEvent(FinishedOperationEvent):

    type: Literal["llm_completed"] = "llm_completed"
    step_type: ModelStepType = ExecutionStepType.LLM_INVOCATION
    status: Literal[ExecutionStepStatus.COMPLETED] = ExecutionStepStatus.COMPLETED
    token_usage: TokenUsage | None = None


class LLMErrorEvent(FinishedOperationEvent):

    type: Literal["llm_error"] = "llm_error"
    step_type: ModelStepType = ExecutionStepType.LLM_INVOCATION
    status: Literal[ExecutionStepStatus.FAILED] = ExecutionStepStatus.FAILED
    error_code: Literal["connection", "rate_limit", "provider", "incomplete", "invalid_response"]
    token_usage: TokenUsage | None = None


class ToolStartedEvent(OperationEvent):

    type: Literal["tool_started"] = "tool_started"
    tool_name: str


class ToolCompletedEvent(FinishedOperationEvent):

    type: Literal["tool_completed"] = "tool_completed"
    step_type: Literal[ExecutionStepType.TOOL_EXECUTION] = ExecutionStepType.TOOL_EXECUTION
    status: Literal[ExecutionStepStatus.COMPLETED] = ExecutionStepStatus.COMPLETED
    tool_name: str


class ToolErrorEvent(FinishedOperationEvent):

    type: Literal["tool_error"] = "tool_error"
    step_type: Literal[ExecutionStepType.TOOL_EXECUTION] = ExecutionStepType.TOOL_EXECUTION
    status: Literal[ExecutionStepStatus.FAILED] = ExecutionStepStatus.FAILED
    tool_name: str
    error_code: Literal["invalid_parameters", "execution_failed"]


"""
Report applied compression as the operation outcome for its correlated LLM start.
"""
class ContextCompressedEvent(FinishedOperationEvent):

    type: Literal["context_compressed"] = "context_compressed"
    step_type: Literal[ExecutionStepType.CONTEXT_COMPRESSION] = (
        ExecutionStepType.CONTEXT_COMPRESSION
    )
    status: Literal[ExecutionStepStatus.COMPLETED] = ExecutionStepStatus.COMPLETED
    token_usage: TokenUsage | None = None
    reduced_context_tokens: NonNegativeInt


class ArtifactCreatedEvent(Event):

    type: Literal["artifact_created"] = "artifact_created"
    iteration: NonNegativeInt
    operation_id: str
    artifact: ArtifactDTO


"""
Carry the usable final result after the persistence transaction commits.
"""
class DoneEvent(Event):

    type: Literal["done"] = "done"
    execution_id: UUID
    status: Literal[ExecutionStatus.COMPLETED, ExecutionStatus.PARTIAL]
    response: AgentResponse


class ErrorEvent(Event):

    type: Literal["error"] = "error"
    execution_id: UUID
    status: Literal[ExecutionStatus.FAILED] = ExecutionStatus.FAILED
    termination_reason: AgentTerminationReason | None = None


"""
Parse the public domain events by type without attaching SSE or provider internals.
"""
type ExecutionEvent = Annotated[
    MetadataEvent
    | IterationStartedEvent
    | LLMStartedEvent
    | LLMCompletedEvent
    | LLMErrorEvent
    | ToolStartedEvent
    | ToolCompletedEvent
    | ToolErrorEvent
    | ContextCompressedEvent
    | ArtifactCreatedEvent
    | DoneEvent
    | ErrorEvent,
    Field(discriminator="type"),
]
