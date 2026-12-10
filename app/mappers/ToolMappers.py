import json

from openai.types.responses import ResponseOutputItem
from openai.types.responses.response_input_param import FunctionCallOutput

from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.enums.ToolExecutionStatus import ToolExecutionStatus
from app.models.metrics.ToolExecutionMetric import ToolExecutionMetrics

"""
Translate between Responses API tool items and the application's tool DTOs.
"""
class ToolMappers:

    """
    Extract function calls and keep their call IDs and raw JSON arguments.
    """
    @staticmethod
    def map_tool_calls(output_items: list[ResponseOutputItem]) -> list[ToolCall]:

        return [
            ToolCall(
                call_id=item.call_id,
                name=item.name,
                arguments=item.arguments,
            )
            for item in output_items
            if item.type == "function_call"
        ]

    """
    Serialize a tool result into a function_call_output item. Reuse the call ID
    so the model can match the result to the original request.
    """
    @staticmethod
    def map_tool_result(result: ToolResult) -> FunctionCallOutput:

        return {
            "type": "function_call_output",
            "call_id": result.call_id,
            "output": json.dumps({
                "success": result.success,
                "output": result.output,
                "error": result.error,
            }),
        }

    """
    Record a tool result with its iteration, outcome, and measured duration.
    """
    @staticmethod
    def map_tool_metrics(
        result: ToolResult, iteration: int, status: ToolExecutionStatus
    ) -> ToolExecutionMetrics:

        return ToolExecutionMetrics(
            call_id=result.call_id,
            name=result.name,
            iteration=iteration,
            success=result.success,
            status=status,
            execution_time=result.execution_time,
        )