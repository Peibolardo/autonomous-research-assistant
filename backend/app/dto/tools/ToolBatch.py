from pydantic import BaseModel, Field

from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult

"""
Separate calls admitted for execution from failed results for repetitions.
"""
class ToolBatch(BaseModel):

    allowed_calls: list[ToolCall] = Field(
        default_factory=list
    )

    # Index rejected results by the original call ID, even when fingerprints match.
    rejected_results: dict[str, ToolResult] = Field(
        default_factory=dict
    )

    repetition_detected: bool = False
