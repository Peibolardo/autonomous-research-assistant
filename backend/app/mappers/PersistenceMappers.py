from pathlib import PureWindowsPath
from uuid import UUID

from pydantic import JsonValue

from app.dto.agents.AgentResponse import AgentResponse
from app.dto.events.ExecutionEvent import (
    ContextCompressedEvent,
    EvaluationEvent,
    FinishedOperationEvent,
    LLMErrorEvent,
    ToolCompletedEvent,
    ToolErrorEvent,
)
from app.dto.metrics.TimeDistribution import TimeDistribution
from app.dto.metrics.TokenUsage import TokenUsage
from app.dto.metrics.ToolExecutionCount import ToolExecutionCount
from app.dto.persistence.AgentExecutionDTO import AgentExecutionDTO
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.persistence.ExecutionStepDTO import ExecutionStepDTO
from app.dto.persistence.SessionDTO import SessionDTO
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.enums.ExecutionStatus import ExecutionStatus
from app.exceptions.custom_exceptions.PersistenceExceptions import ArtifactFileNotFoundError
from app.models.AgentExecution import AgentExecution
from app.models.Artifact import Artifact
from app.models.ExecutionStep import ExecutionStep
from app.models.Session import Session
from app.tools.implementations.document_generator.DocumentGeneratorResult import (
    DocumentGeneratorResult,
)

"""
Map persistence entities and transport-independent DTOs without loading relationships.
"""
class PersistenceMappers:

    """
    Return session metadata from the loaded columns.
    """
    @staticmethod
    def to_session_dto(session: Session) -> SessionDTO:
        return SessionDTO.model_validate(session, from_attributes=True)

    """
    Read execution details and rebuild the existing metric DTOs from JSONB.
    """
    @staticmethod
    def to_execution_dto(execution: AgentExecution) -> AgentExecutionDTO:
        return AgentExecutionDTO(
            id=execution.id,
            session_id=execution.session_id,
            request_message=execution.request_message,
            final_response=execution.final_response,
            model=execution.model,
            status=ExecutionStatus(execution.status),
            termination_reason=(
                AgentTerminationReason(execution.termination_reason)
                if execution.termination_reason is not None
                else None
            ),
            iterations=execution.iterations,
            context_compressions=execution.context_compressions,
            tool_calls_count=execution.tool_calls_count,
            token_usage=(
                TokenUsage.model_validate(execution.token_usage) if execution.token_usage else None
            ),
            execution_times=TimeDistribution.model_validate(execution.execution_times),
            tool_execution_count=ToolExecutionCount.model_validate(execution.tool_execution_count),
            research_summary=execution.research_summary,
            total_execution_time=execution.total_execution_time,
            created_at=execution.created_at,
            completed_at=execution.completed_at,
        )

    """
    Update a loaded execution with its final response and run-level metrics.
    """
    @staticmethod
    def apply_response(
        execution: AgentExecution,
        response: AgentResponse,
        *,
        context_compressions: int,
        tool_calls_count: int,
        research_summary: str | None,
    ) -> None:
        execution.final_response = response.content
        execution.model = response.model
        execution.status = ExecutionStatus(response.status.value).value
        execution.termination_reason = (
            response.termination_reason.value if response.termination_reason is not None else None
        )
        execution.iterations = response.iterations
        execution.context_compressions = context_compressions
        execution.tool_calls_count = tool_calls_count
        execution.token_usage = response.usage.model_dump(mode="json") if response.usage else {}
        execution.execution_times = response.execution_times.model_dump(mode="json")
        execution.tool_execution_count = response.tool_execution_count.model_dump(mode="json")
        execution.research_summary = research_summary
        execution.total_execution_time = response.total_execution_time

    """
    Convert a finished step to a row while preserving its operation start timestamp.
    """
    @staticmethod
    def to_step(execution_id: UUID, step: ExecutionStepDTO) -> ExecutionStep:

        return ExecutionStep(
            id=step.step_id,
            execution_id=execution_id,
            iteration=step.iteration,
            sequence=step.sequence,
            step_type=step.step_type.value,
            status=step.status.value,
            input_data=step.input_data,
            output_data=step.output_data,
            token_usage=step.token_usage.model_dump(mode="json") if step.token_usage else None,
            execution_time=step.execution_time,
            started_at=step.started_at,
        )

    """
    Map a finished event to the step collected for persistence.
    """
    @staticmethod
    def from_step_event(event: FinishedOperationEvent) -> ExecutionStepDTO:

        data = event.model_dump()

        input_data = {}
        output_data: dict[str, JsonValue] = {}

        if isinstance(event, (ToolCompletedEvent, ToolErrorEvent)):
            input_data = {
                "tool_name": event.tool_name,
                "tool_call_id": event.tool_call_id,
            }

        if isinstance(event, (LLMErrorEvent, ToolErrorEvent)):
            output_data["error_code"] = event.error_code

        if isinstance(event, ContextCompressedEvent):
            output_data["reduced_context_tokens"] = event.reduced_context_tokens

        # Save the structured evaluation result with its execution step.
        if isinstance(event, EvaluationEvent):
            output_data["evaluation_result"] = event.evaluation_result.model_dump(mode="json")


        data["input_data"] = input_data or None
        data["output_data"] = output_data or None

        return ExecutionStepDTO.model_validate(data)

    """
    Return the recorded step fields for execution history.
    """
    @staticmethod
    def to_step_dto(step: ExecutionStep) -> ExecutionStepDTO:
        return ExecutionStepDTO.model_validate(step, from_attributes=True)

    """
    Associate an artifact storage reference with the execution.
    """
    @staticmethod
    def to_artifact(execution_id: UUID, artifact: ArtifactDTO) -> Artifact:
        return Artifact(execution_id=execution_id, **artifact.model_dump(exclude={"id"}))

    """
    Return stored artifact metadata with a relative reference and a plain filename.
    """
    @staticmethod
    def to_artifact_dto(artifact: Artifact) -> ArtifactDTO:
        reference = PureWindowsPath(artifact.file_path)
        filename = artifact.filename
        if (
            reference.drive
            or reference.root
            or not reference.parts
            or ".." in reference.parts
            or ":" in artifact.file_path
            or "\0" in artifact.file_path
            or PureWindowsPath(filename).name != filename
            or filename in {".", ".."}
            or ":" in filename
            or "\0" in filename
        ):
            raise ArtifactFileNotFoundError("Artifact file not found.")

        return ArtifactDTO.model_validate(artifact, from_attributes=True)

    """
    Map a generated Markdown document to its relative artifact reference.
    """
    @staticmethod
    def from_document_result(
        document: DocumentGeneratorResult,
    ) -> ArtifactDTO:

        return ArtifactDTO(
            filename=document.filename,
            file_path=document.filename,
            artifact_type="markdown",
        )
