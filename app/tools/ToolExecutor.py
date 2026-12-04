import logging

from pydantic import ValidationError

from app.dto.ToolCall import ToolCall
from app.dto.ToolResult import ToolResult
from app.exceptions.ToolsExceptions import (
    ToolExecutionError,
    ToolNotFoundError,
    ToolValidationError,
)
from app.tools.ToolRegistry import ToolRegistry


class ToolExecutor:
    def __init__(self, registry: ToolRegistry) -> None:

        self.logger = logging.getLogger(__name__)
        self.registry = registry

    async def execute_tool(self, call: ToolCall) -> ToolResult:
        try:
            tool = self.registry.get_tool(call.name)
            self.logger.info("Executing tool %r", tool.name)

            try:
                arguments = tool.parameters.model_validate_json(call.arguments)

            except ValidationError as exc:
                raise ToolValidationError(f"Invalid arguments for tool '{call.name}'") from exc

            result = await tool.execute(arguments)

            self.logger.info(f"Tool executed successfully: {tool.name}")

            return ToolResult(
                call_id=call.call_id,
                name=call.name,
                success=True,
                output=result,
            )

        except (ToolNotFoundError, ToolValidationError, ToolExecutionError) as exc:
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
            )
