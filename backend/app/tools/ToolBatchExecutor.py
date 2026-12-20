import asyncio
from datetime import UTC, datetime
from itertools import groupby
from time import perf_counter

from pydantic import ValidationError

from app.dto.events.OperationContext import OperationContext
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.exceptions.custom_exceptions.ToolsExceptions import ToolNotFoundError
from app.infraestructure.PublisherService import PublisherService
from app.mappers.PersistenceMappers import PersistenceMappers
from app.tools.implementations.document_generator.DocumentGeneratorResult import (
    DocumentGeneratorResult,
)
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)
from app.tools.ToolExecutor import ToolExecutor

"""
Execute admitted tool calls in request order, with bounded overlap for compatible tools.
"""
class ToolBatchExecutor:

    """
    Keep the executor responsible for validating calls and mapping tool failures.
    """
    def __init__(self, tool_executor: ToolExecutor) -> None:

        self.tool_executor = tool_executor

    """
    CONCURRENT TOOL EXECUTION

    - groupby(): Groups consecutive tool calls by their concurrency
    compatibility, preserving exclusive execution boundaries.

    - create_task(): Schedules coroutines on the event loop without
    waiting for each operation individually.

    - Semaphore: Limits simultaneous tool executions. Permits are
    automatically acquired and released through async with.

    - gather(): Awaits concurrent tasks and returns their results
    in the original task order, regardless of completion order.

    - Cancellation: Unexpected exceptions trigger cancellation and
    cleanup of unfinished tasks before propagating the failure.
    Expected tool failures return unsuccessful ToolResult objects
    without interrupting other tasks.

    Concurrency limits and exclusive execution apply per batch.
    Pass the same output token limit to both concurrent and sequential calls.
    Async concurrency does not imply parallel CPU execution.
    """
    async def execute_batch(
        self, tool_calls: list[ToolCall], max_concurrent_calls: int, operation_contexts: dict[str, OperationContext], publisher: PublisherService, max_tool_output_tokens: int
    ) -> list[ToolResult]:

        if max_concurrent_calls < 1:
            raise ValueError("Maximum concurrent tool calls must be positive.")

        # Create the semaphore with the max concurrent executions based on the config concurrent calls
        semaphore = asyncio.Semaphore(max_concurrent_calls)

        results: list[ToolResult] = []
        for supports_concurrency, calls in groupby(tool_calls, key=self._supports_concurrency):
            if supports_concurrency:
                tasks = [
                    asyncio.create_task(self._execute_with_semaphore(call, semaphore, operation_contexts[call.call_id], publisher, max_tool_output_tokens), )
                    for call in calls
                ]

                try:
                    results.extend(await asyncio.gather(*tasks))

                except BaseException:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                    raise

            else:
                for call in calls:
                    results.append(
                        await self._execute_tool(
                            call, operation_contexts[call.call_id], publisher, max_tool_output_tokens,
                        )
                    )

        return results

    """
    Look up the tool's concurrency flag. Let the executor report unknown tools.
    """
    def _supports_concurrency(self, tool_call: ToolCall) -> bool:
        try:
            return self.tool_executor.registry.get_tool(tool_call.name).supports_concurrency
        
        except ToolNotFoundError:
            return False

    """
    Execute one call while holding a slot in the concurrency limit.
    """
    async def _execute_with_semaphore(
        self, tool_call: ToolCall, semaphore: asyncio.Semaphore, context: OperationContext, publisher: PublisherService, max_tool_output_tokens: int
    ) -> ToolResult:
        async with semaphore:
            return await self._execute_tool(tool_call, context, publisher, max_tool_output_tokens)


    """
    Run one tool and publish its start and outcome using the same operation context.
    """
    async def _execute_tool(
        self,
        tool_call: ToolCall,
        context: OperationContext,
        publisher: PublisherService,
        max_tool_output_tokens: int
    ) -> ToolResult:

        started_at = datetime.now(UTC)

        await publisher.publish_tool_started(context, tool_call)

        start_time = perf_counter()
        result = await self.tool_executor.execute_tool(tool_call, max_tool_output_tokens)
        execution_time = result.execution_time
        if execution_time is None:
            execution_time = perf_counter() - start_time

        if result.success:

            # Validate document metadata before reporting a successful tool outcome.
            try:
                artifact = self._get_generated_artifact(tool_call, result)
            except ValidationError:
                result = ToolResult(
                    call_id=result.call_id,
                    name=result.name,
                    success=False,
                    error="Invalid document metadata.",
                    execution_time=result.execution_time,
                )
                await publisher.publish_tool_error(
                    context, started_at, tool_call, execution_time, "execution_failed",
                )
            else:
                await publisher.publish_tool_completed(
                    context, started_at, tool_call, execution_time,
                )
                if artifact is not None:
                    await publisher.publish_artifact_created(context, artifact)

        else:
            await publisher.publish_tool_error(
                context, started_at, tool_call, execution_time, "execution_failed",
            )

        return result

    """
    Read artifact metadata returned by successful document generation.
    """
    def _get_generated_artifact(
        self,
        tool_call: ToolCall,
        result: ToolResult,
    ) -> ArtifactDTO | None:

        if not result.success or result.output is None:
            return None

        if tool_call.name != DocumentGeneratorTool.name:
            return None

        document = DocumentGeneratorResult.model_validate_json(
            result.output
        )

        return PersistenceMappers.from_document_result(document)

