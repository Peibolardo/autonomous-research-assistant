import asyncio
from itertools import groupby

from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.exceptions.custom_exceptions.ToolsExceptions import ToolNotFoundError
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
    Async concurrency does not imply parallel CPU execution.
    """
    async def execute_batch(
        self, tool_calls: list[ToolCall], max_concurrent_calls: int
    ) -> list[ToolResult]:

        if max_concurrent_calls < 1:
            raise ValueError("Maximum concurrent tool calls must be positive.")

        semaphore = asyncio.Semaphore(max_concurrent_calls)

        results: list[ToolResult] = []
        for supports_concurrency, calls in groupby(tool_calls, key=self._supports_concurrency):
            if supports_concurrency:
                tasks = [
                    asyncio.create_task(self._execute_with_semaphore(call, semaphore))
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
                    results.append(await self.tool_executor.execute_tool(call))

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
        self, tool_call: ToolCall, semaphore: asyncio.Semaphore
    ) -> ToolResult:
        async with semaphore:
            return await self.tool_executor.execute_tool(tool_call)

