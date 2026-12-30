import logging
from time import perf_counter

from pydantic import ValidationError

from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.exceptions.custom_exceptions.ToolsExceptions import (
    ToolExecutionError,
    ToolNotFoundError,
    ToolValidationError,
)
from app.infraestructure.TokenEstimator import TokenEstimator
from app.tools.ToolExecutionOutput import ToolExecutionOutput
from app.tools.ToolRegistry import ToolRegistry
from app.tools.ToolUtils import ToolUtils

"""
Resolve registered tools, validate their arguments, and run them asynchronously.
Return each outcome with the call ID supplied by the caller.
"""
class ToolExecutor:
    """
    Keep the tool registry and tokenizer used to cap tool output.
    """
    def __init__(self, registry: ToolRegistry, estimator: TokenEstimator) -> None:

        self.logger = logging.getLogger(__name__)
        self.registry = registry
        self.estimator = estimator

    """
    Look up the requested tool, parse and validate its JSON arguments with its
    parameter model, and await execution. Return the text output and keep any
    internal metadata on success.
    Unknown tools, invalid arguments, and expected execution failures return
    a failed ToolResult with a public message. Unexpected exceptions propagate.
    Measure execution in seconds after validation and record token counts before
    and after applying the per-tool output limit.
    """
    async def execute_tool(self, call: ToolCall, max_tool_output_tokens: int) -> ToolResult:
        start_time: float | None = None
        try:
            tool = self.registry.get_tool(call.name)
            self.logger.info("Executing tool %r", tool.name)

            try:
                # Check the argument received are correct
                arguments = tool.validate_arguments(call.arguments)

            except ValidationError as exc:
                raise ToolValidationError(f"Invalid arguments for tool '{call.name}'") from exc

            start_time = perf_counter()

            # Execute the tool
            execution_output = await tool.execute(arguments)

            # Measure the tool call before counting or truncating its output.
            execution_time: float | None = perf_counter() - start_time

            # Keep internal metadata separate so only the text counts toward the output limit.
            if isinstance(execution_output, ToolExecutionOutput):
                result = execution_output.output
                metadata = execution_output.metadata
            else:
                result = execution_output
                metadata = None


            original_output_tokens = self.estimator.count_tokens(result)
            output_tokens = original_output_tokens

            truncated = original_output_tokens > max_tool_output_tokens

            if truncated:
                self.logger.info("Truncating tool output | tool=%s | original_tokens=%d | limit=%d", tool.name, original_output_tokens, max_tool_output_tokens)

                # Apply the per-tool limit before the agent allocates the batch budget.
                result = ToolUtils.truncate_tool_output(result, max_tool_output_tokens, self.estimator)

                # Count the returned text after truncation.
                output_tokens = self.estimator.count_tokens(result)

            self.logger.info("Tool executed successfully: %s", tool.name)

            return ToolResult(
                call_id=call.call_id,
                name=call.name,
                success=True,
                output=result,
                metadata=metadata,
                truncated=truncated,
                execution_time=execution_time,
                original_output_tokens=original_output_tokens,
                output_tokens=output_tokens,
            )

        except (ToolNotFoundError, ToolValidationError, ToolExecutionError) as exc:
            execution_time = perf_counter() - start_time if start_time is not None else None
            self.logger.warning(
                "Tool execution failed | tool=%r | call_id=%r | error=%s",
                call.name,
                call.call_id,
                type(exc).__name__,
            )
            return ToolResult(
                call_id=call.call_id,
                name=call.name,
                success=False,
                error=exc.public_message,
                execution_time=execution_time,
            )
