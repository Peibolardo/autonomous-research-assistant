from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, NonNegativeInt

from app.dto.agents.AgentResponse import AgentResponse
from app.dto.evaluation.EvaluationResult import EvaluationResult
from app.dto.events.ExecutionEventType import ExecutionEventType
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

    execution_id: UUID

    timestamp: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))


class MetadataEvent(Event):

    type: Literal[ExecutionEventType.METADATA] = ExecutionEventType.METADATA
    session_id: UUID
    execution_id: UUID


class IterationStartedEvent(Event):

    type: Literal[ExecutionEventType.ITERATION_STARTED] = ExecutionEventType.ITERATION_STARTED
    iteration: NonNegativeInt


"""
Correlate the start and outcome of an operation by ID and execution-wide sequence.
"""
class OperationEvent(Event):

    iteration: NonNegativeInt
    sequence: NonNegativeInt
    step_id: UUID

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
    ExecutionStepType.EVALUATION,
]


class LLMStartedEvent(OperationEvent):

    type: Literal[ExecutionEventType.LLM_STARTED] = ExecutionEventType.LLM_STARTED
    step_type: ModelStepType = ExecutionStepType.LLM_INVOCATION


class LLMCompletedEvent(FinishedOperationEvent):

    type: Literal[ExecutionEventType.LLM_COMPLETED] = ExecutionEventType.LLM_COMPLETED
    step_type: ModelStepType = ExecutionStepType.LLM_INVOCATION
    status: Literal[ExecutionStepStatus.COMPLETED] = ExecutionStepStatus.COMPLETED
    token_usage: TokenUsage | None = None


class LLMErrorEvent(FinishedOperationEvent):

    type: Literal[ExecutionEventType.LLM_ERROR] = ExecutionEventType.LLM_ERROR
    step_type: ModelStepType = ExecutionStepType.LLM_INVOCATION
    status: Literal[ExecutionStepStatus.FAILED] = ExecutionStepStatus.FAILED
    error_code: Literal[
        "connection", "rate_limit", "provider", "incomplete",
        "invalid_response", "compression_not_applied", "cancelled",
    ]
    token_usage: TokenUsage | None = None


class ToolStartedEvent(OperationEvent):

    type: Literal[ExecutionEventType.TOOL_STARTED] = ExecutionEventType.TOOL_STARTED
    tool_name: str
    tool_call_id: str


class ToolCompletedEvent(FinishedOperationEvent):

    type: Literal[ExecutionEventType.TOOL_COMPLETED] = ExecutionEventType.TOOL_COMPLETED
    step_type: Literal[ExecutionStepType.TOOL_EXECUTION] = ExecutionStepType.TOOL_EXECUTION
    status: Literal[ExecutionStepStatus.COMPLETED] = ExecutionStepStatus.COMPLETED
    tool_name: str
    tool_call_id: str


class ToolErrorEvent(FinishedOperationEvent):

    type: Literal[ExecutionEventType.TOOL_ERROR] = ExecutionEventType.TOOL_ERROR
    step_type: Literal[ExecutionStepType.TOOL_EXECUTION] = ExecutionStepType.TOOL_EXECUTION
    status: Literal[ExecutionStepStatus.FAILED] = ExecutionStepStatus.FAILED
    tool_name: str
    tool_call_id: str
    error_code: Literal["invalid_parameters", "execution_failed"]


"""
Report applied compression as the operation outcome for its correlated LLM start.
"""
class ContextCompressedEvent(FinishedOperationEvent):

    type: Literal[ExecutionEventType.CONTEXT_COMPRESSED] = ExecutionEventType.CONTEXT_COMPRESSED
    step_type: Literal[ExecutionStepType.CONTEXT_COMPRESSION] = (
        ExecutionStepType.CONTEXT_COMPRESSION
    )
    status: Literal[ExecutionStepStatus.COMPLETED] = ExecutionStepStatus.COMPLETED
    token_usage: TokenUsage | None = None
    reduced_context_tokens: NonNegativeInt

"""
Report the evaluator's structured result and token usage for a completed evaluation.
"""
class EvaluationEvent(FinishedOperationEvent):

    type: Literal[ExecutionEventType.EVALUATION] = ExecutionEventType.EVALUATION
    step_type: Literal[ExecutionStepType.EVALUATION] = (
        ExecutionStepType.EVALUATION
    )
    status: Literal[ExecutionStepStatus.COMPLETED] = ExecutionStepStatus.COMPLETED
    token_usage: TokenUsage | None = None
    evaluation_result: EvaluationResult


"""
Describe a stored artifact and identify the tool operation that produced it.
"""
class ArtifactCreatedEvent(Event):

    type: Literal[ExecutionEventType.ARTIFACT_CREATED] = ExecutionEventType.ARTIFACT_CREATED
    iteration: NonNegativeInt
    operation_id: str
    artifact: ArtifactDTO


"""
Carry the usable final result after the persistence transaction commits.
"""
class DoneEvent(Event):

    type: Literal[ExecutionEventType.DONE] = ExecutionEventType.DONE
    execution_id: UUID
    status: Literal[ExecutionStatus.COMPLETED, ExecutionStatus.PARTIAL]
    response: AgentResponse


class ErrorEvent(Event):

    type: Literal[ExecutionEventType.ERROR] = ExecutionEventType.ERROR
    execution_id: UUID
    status: Literal[ExecutionStatus.FAILED] = ExecutionStatus.FAILED
    termination_reason: AgentTerminationReason | None = None
    error: str = "Agent execution failed."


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
    | EvaluationEvent
    | ArtifactCreatedEvent
    | DoneEvent
    | ErrorEvent,
    Field(discriminator="type"),
]
