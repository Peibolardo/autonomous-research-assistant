import json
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
    Measure execution in seconds after validation and cap the successful output.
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

            # Measure the tool call before counting or truncating its output.
            execution_output = await tool.execute(arguments)
            execution_time: float | None = perf_counter() - start_time

            # Keep internal metadata separate so only the text counts toward the output limit.
            if isinstance(execution_output, ToolExecutionOutput):
                result = execution_output.output
                metadata = execution_output.metadata
            else:
                result = execution_output
                metadata = None

            output_tokens = self.estimator.count_tokens(result)

            truncated = output_tokens > max_tool_output_tokens

            if truncated:
                self.logger.info("Truncating tool output | tool=%s | original_tokens=%d | limit=%d", tool.name, output_tokens, max_tool_output_tokens)

                result = self._truncate_tool_output(result ,max_tool_output_tokens)

            self.logger.info("Tool executed successfully: %s", tool.name)

            return ToolResult(
                call_id=call.call_id,
                name=call.name,
                success=True,
                output=result,
                metadata=metadata,
                truncated=truncated,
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


    """
    Shorten tool text and preserve JSON metadata when the content field can be reduced.
    """
    def _truncate_tool_output(self, result: str, max_tool_output_tokens: int) -> str:

        try:
            parsed_result = json.loads(result)

        except json.JSONDecodeError:
            # Plain-text output.
            return self.estimator.tokenize_and_truncate_result(max_tool_output_tokens, result)

        if isinstance(parsed_result, dict):

            content = parsed_result.get("content")

            if isinstance(content, str):

                # Reserve tokens for the JSON wrapper before shortening its content.
                parsed_result["content"] = ""

                metadata_tokens = self.estimator.count_tokens(json.dumps(parsed_result, ensure_ascii=False))

                available_content_tokens = max(0, max_tool_output_tokens - metadata_tokens)

                while True:

                    parsed_result["content"] = (
                        self.estimator.tokenize_and_truncate_result(available_content_tokens, content)
                    )

                    serialized_result = json.dumps(parsed_result, ensure_ascii=False)

                    output_tokens = self.estimator.count_tokens(serialized_result)

                    if output_tokens <= max_tool_output_tokens:
                        return serialized_result

                    if available_content_tokens == 0:
                        break

                    # JSON escaping can increase the token count after serialization.
                    excess_tokens = output_tokens - max_tool_output_tokens

                    available_content_tokens = max(0, available_content_tokens - excess_tokens)

        raise ToolExecutionError("Tool output cannot be safely truncated within the token limit.")
