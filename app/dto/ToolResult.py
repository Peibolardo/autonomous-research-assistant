from typing import Self

from pydantic import BaseModel, StrictStr, model_validator


# Record the outcome of a tool invocation with the original call ID and tool name.
# Successful results carry output. Failed results carry an error message.
class ToolResult(BaseModel):
    call_id: str
    name: str
    success: bool
    output: StrictStr | None = None
    error: StrictStr | None = None

    @model_validator(mode="after")
    def validate_outcome(self) -> Self:
        if self.success and (self.output is None or self.error is not None):
            raise ValueError("A successful tool result requires output and no error")
        if not self.success and (self.output is not None or not self.error):
            raise ValueError("An unsuccessful tool result requires an error and no output")
        return self
