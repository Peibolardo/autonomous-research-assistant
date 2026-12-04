import logging
from app.exceptions.ToolsExceptions import ToolExecutionError, ToolNotFoundError, ToolValidationError
from app.tools import ToolRegistry
import app.dto.ToolCall as ToolCall
import app.dto.ToolResult as ToolResult
from pydantic import ValidationError

# Run tools by name using the supplied registry.
class ToolExecutor():

    # Keep the registry and initialize the module logger.
    def __init__(self, registry: ToolRegistry):
        
        self.logger = logging.getLogger(__name__)
        self.registry = registry


    # Dispatch a tool invocation through the registry and log its outcome.
    async def execute_tool(self, call: ToolCall) -> ToolResult:

        try:
            self.logger.info(f"Executing tool: {call.name}")
            tool = self.registry.get_tool(call.name)

            try: 

                arguments = tool.parameters.model_validate_json(
                    call.arguments
                )

            except ValidationError as exc:
                raise ToolValidationError(
                    f"Invalid arguments for tool '{call.name}'"
                ) from exc    

            result = await tool.execute(arguments)

            self.logger.info(f"Tool executed successfully: {tool.name}")

            return ToolResult(
                call_id=call.call_id,
                name=call.name,
                success=True,
                output=result,    
            )
        
        except (
            ToolNotFoundError,
            ToolValidationError,
            ToolExecutionError,
        ) as exc:

            self.logger.warning(
                "Tool execution failed | tool=%s | call_id=%s | error=%s",
                call.name,
                call.call_id,
                type(exc).__name__,
            )

            return ToolResult(
                call_id=call.call_id,
                name=call.name,
                success=False,
                error=str(exc),
            )