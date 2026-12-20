import asyncio
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Literal
from uuid import UUID

from app.dto.evaluation.EvaluationResult import EvaluationResult
from app.dto.events.ExecutionEvent import (
    ArtifactCreatedEvent,
    ContextCompressedEvent,
    EvaluationEvent,
    ExecutionEvent,
    IterationStartedEvent,
    LLMCompletedEvent,
    LLMErrorEvent,
    LLMStartedEvent,
    MetadataEvent,
    ModelStepType,
    ToolCompletedEvent,
    ToolErrorEvent,
    ToolStartedEvent,
)
from app.dto.events.OperationContext import OperationContext
from app.dto.llms.LLMResponse import LLMResponse
from app.dto.metrics.TokenUsage import TokenUsage
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.tools.ToolCall import ToolCall
from app.enums.ExecutionStepType import ExecutionStepType
from app.state.ExecutionState import ExecutionState

"""
Buffer execution events in order for one stream consumer.
"""
class PublisherService:

    """
    Create a queue for one execution.
    """
    def __init__(self) -> None:
        self._queue: asyncio.Queue[ExecutionEvent | None] = (
            asyncio.Queue()
        )

    """
    Enqueue an execution event for the stream consumer.
    """
    async def publish(self, event: ExecutionEvent) -> None:
        await self._queue.put(event)

    """
    Yield buffered events until the close marker arrives.
    """
    async def subscribe(self) -> AsyncIterator[ExecutionEvent]:

        while True:

            event = await self._queue.get()

            if event is None:
                break

            yield event

    """
    Signal end of stream after the queued events have been read.
    """
    async def close(self) -> None:

        await self._queue.put(None)




    """
    Identify the session and execution associated with the stream.
    """
    async def publish_metadata_event(self, session_id: UUID, execution_id: UUID) -> None:

        await self.publish(
            MetadataEvent(
                session_id=session_id,
                execution_id=execution_id,
            )
        )

    """
    Publish the first event for an admitted research iteration.
    """
    async def publish_iteration_started(self, state: ExecutionState) -> None:

        await self.publish(IterationStartedEvent(execution_id=state.execution_id, iteration=state.iteration))

    """
    Publish the operation ID and sequence for the model call about to start.
    """
    async def publish_llm_started(
        self, operation_context: OperationContext, step_type: ModelStepType = ExecutionStepType.LLM_INVOCATION,

    ) -> None:

        await self.publish(
            LLMStartedEvent(
                execution_id=operation_context.execution_id,
                iteration=operation_context.iteration,
                step_id=operation_context.step_id,
                sequence=operation_context.sequence,
                step_type=step_type,
            )
        )

    """
    Publish the model response outcome after checking its status and any caller constraints.
    """
    async def publish_llm_outcome(
        self,
        operation_context: OperationContext,
        started_at: datetime,
        response: LLMResponse,
        step_type: ModelStepType = ExecutionStepType.LLM_INVOCATION,
        *,
        valid_response: bool = True,
    ) -> None:

        if response.status == "completed" and valid_response:

            await self.publish(
                LLMCompletedEvent(
                    execution_id=operation_context.execution_id,
                    iteration=operation_context.iteration,
                    step_id=operation_context.step_id,
                    step_type=step_type,
                    sequence=operation_context.sequence,
                    started_at=started_at,
                    execution_time=response.execution_time,
                    token_usage=response.usage,
                )
            )

        else:

            await self.publish_llm_error(
                operation_context,
                started_at,
                response.execution_time,
                error_code=(
                    "incomplete"
                    if response.status == "incomplete"
                    else "invalid_response"
                ),
                step_type=step_type,
                token_usage=response.usage,
            )

    """
    Publish the start of a tool call with its provider call ID.
    """
    async def publish_tool_started(
            self,
            context: OperationContext,
            tool_call: ToolCall,
        ) -> None:
    
            await self.publish(
                ToolStartedEvent(
                    execution_id=context.execution_id,
                    iteration=context.iteration,
                    step_id=context.step_id,
                    sequence=context.sequence,
                    tool_call_id=tool_call.call_id,
                    tool_name=tool_call.name,
                )
            )

    """
    Publish a successful tool outcome and its elapsed time.
    """
    async def publish_tool_completed(
        self,
        context: OperationContext,
        started_at: datetime,
        tool_call: ToolCall,
        execution_time: float,
    ) -> None:

        await self.publish(
            ToolCompletedEvent(
                execution_id=context.execution_id,
                iteration=context.iteration,
                step_id=context.step_id,
                sequence=context.sequence,
                started_at=started_at,
                execution_time=execution_time,
                tool_name=tool_call.name,
                tool_call_id=tool_call.call_id,
            )
        )

    """
    Publish a failed tool outcome with a public error code.
    """
    async def publish_tool_error(
        self,
        context: OperationContext,
        started_at: datetime,
        tool_call: ToolCall,
        execution_time: float,
        error_code: Literal[
            "invalid_parameters",
            "execution_failed",
        ],
    ) -> None:

        await self.publish(
            ToolErrorEvent(
                execution_id=context.execution_id,
                iteration=context.iteration,
                step_id=context.step_id,
                sequence=context.sequence,
                started_at=started_at,
                execution_time=execution_time,
                tool_name=tool_call.name,
                tool_call_id=tool_call.call_id,
                error_code=error_code,
            )
    )

    """
    Publish an accepted compression with the token reduction it achieved.
    """
    async def publish_context_compressed(
        self,
        context: OperationContext,
        started_at: datetime,
        response: LLMResponse,
        reduced_context_tokens: int,
    ) -> None:

        await self.publish(
            ContextCompressedEvent(
                execution_id=context.execution_id,
                iteration=context.iteration,
                step_id=context.step_id,
                sequence=context.sequence,
                started_at=started_at,
                execution_time=response.execution_time,
                token_usage=response.usage,
                reduced_context_tokens=reduced_context_tokens,
            )
        )

    """
    Link the generated file metadata to the tool operation that produced it.
    """
    async def publish_artifact_created(
        self,
        context: OperationContext,
        artifact: ArtifactDTO,
    ) -> None:

        await self.publish(
            ArtifactCreatedEvent(
                execution_id=context.execution_id,
                iteration=context.iteration,
                operation_id=str(context.step_id),
                artifact=artifact,
            )
        )

    """
    Publish a model operation failure with a public error code and any reported usage.
    """
    async def publish_llm_error(
        self,
        operation_context: OperationContext,
        started_at: datetime,
        execution_time: float,
        error_code: Literal[
            "connection",
            "rate_limit",
            "provider",
            "incomplete",
            "invalid_response",
            "compression_not_applied",
            "cancelled",
        ],
        step_type: ModelStepType = ExecutionStepType.LLM_INVOCATION,
        token_usage: TokenUsage | None = None,
    ) -> None:

        await self.publish(
            LLMErrorEvent(
                execution_id=operation_context.execution_id,
                iteration=operation_context.iteration,
                step_id=operation_context.step_id,
                sequence=operation_context.sequence,
                step_type=step_type,
                started_at=started_at,
                execution_time=execution_time,
                error_code=error_code,
                token_usage=token_usage,
            )
        )

    """
    Publish a completed evaluation using the same operation ID as its start event.
    """
    async def publish_evaluation_completed(
        self,
        context: OperationContext,
        started_at: datetime,
        response: LLMResponse,
        evaluation_result: EvaluationResult,
    ) -> None:

        await self.publish(
            EvaluationEvent(
                execution_id=context.execution_id,
                iteration=context.iteration,
                step_id=context.step_id,
                sequence=context.sequence,
                started_at=started_at,
                execution_time=response.execution_time,
                token_usage=response.usage,
                evaluation_result=evaluation_result,
            )
        )
    