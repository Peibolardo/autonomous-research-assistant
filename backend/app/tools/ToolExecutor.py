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
from app.tools.ToolRegistry import ToolRegistry

"""
Resolve registered tools, validate their arguments, and run them asynchronously.
Return each outcome with the call ID supplied by the caller.
"""
class ToolExecutor:
    """
    Keep the shared tool registry and initialize the module logger.
    """
    def __init__(self, registry: ToolRegistry) -> None:
        self.logger = logging.getLogger(__name__)
        self.registry = registry

    """
    Look up the requested tool, parse and validate its JSON arguments with its
    parameter model, and await execution. Return the text output on success.
    Unknown tools, invalid arguments, and expected execution failures return
    a failed ToolResult with a public message. Unexpected exceptions propagate.
    Measure execution in seconds only after the tool has passed validation.
    """
    async def execute_tool(self, call: ToolCall) -> ToolResult:
        start_time: float | None = None
        try:
            tool = self.registry.get_tool(call.name)
            self.logger.info("Executing tool %r", tool.name)

            try:
                arguments = tool.parameters.model_validate_json(call.arguments)

            except ValidationError as exc:
                raise ToolValidationError(f"Invalid arguments for tool '{call.name}'") from exc

            start_time = perf_counter()
            result = await tool.execute(arguments)
            execution_time: float | None = perf_counter() - start_time

            self.logger.info("Tool executed successfully: %s", tool.name)

            return ToolResult(
                call_id=call.call_id,
                name=call.name,
                success=True,
                output=result,
                execution_time=execution_time,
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
