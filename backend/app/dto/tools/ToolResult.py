from typing import Self

from pydantic import BaseModel, Field, StrictStr, model_validator

"""
Record a tool invocation's outcome with its original call ID and tool name.
Successful calls carry text output and a truncation flag. Optional metadata
stays available to the agent during execution.
Failed calls carry an error message.
"""
class ToolResult(BaseModel):
    call_id: str
    name: str
    success: bool
    output: StrictStr | None = None
    error: StrictStr | None = None
    truncated: bool = False
    metadata: BaseModel | None = Field(default=None, exclude=True)

    # Count the raw tool output and the text carried by this result, respectively.
    original_output_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)

    execution_time: float | None = None

    """
    Check that a successful result contains output and that a failed result
    contains a nonempty error message. Reject a result that contains both.
    """
    @model_validator(mode="after")
    def validate_outcome(self) -> Self:
        if self.success and (self.output is None or self.error is not None):
            raise ValueError("A successful tool result requires output and no error")
        if not self.success and (self.output is not None or not self.error):
            raise ValueError("An unsuccessful tool result requires an error and no output")
        return self
