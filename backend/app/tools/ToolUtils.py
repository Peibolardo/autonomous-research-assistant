import json

from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult

"""
Provide helpers for identifying repeated tool calls and reporting blocked repeats.
"""
class ToolUtils:

    """
    Return a failed ToolResult for a blocked repeat, preserving the original call ID.
    """
    @staticmethod
    def build_repetition_result(tool_call: ToolCall) -> ToolResult:
        return ToolResult(
            call_id=tool_call.call_id,
            name=tool_call.name,
            success=False,
            output=None,
            error=(
                "Identical tool call repetition limit reached. "
                "Use previously gathered information or "
                "request a different operation."
            ),
        )

    """
    Fingerprint a call by tool name and normalized JSON arguments. Use the raw
    arguments if they cannot be parsed as JSON.
    """
    @staticmethod
    def get_tool_fingerprint(tool_call: ToolCall) -> str:

        try:
            arguments = json.loads(tool_call.arguments)
            normalized_arguments = json.dumps(
                arguments,
                sort_keys=True,
                separators=(",", ":"),
            )
        except json.JSONDecodeError:
            normalized_arguments = tool_call.arguments

        return f"{tool_call.name}:{normalized_arguments}"

    """
    Return a failed ToolResult for excessive iteration tools
    """
    @staticmethod
    def build_rejected_result(tool_call: ToolCall) -> ToolResult:
        return ToolResult(
            call_id=tool_call.call_id,
            name=tool_call.name,
            success=False,
            output=None,
            error=(
                "Tool call rejected because the available tool-call limit "
                "for this iteration has been reached. Prioritize remaining "
                "research operations within the supplied execution constraints."
            ),
        )
