from pydantic import BaseModel


# Record the outcome of a tool invocation with the original call ID and tool name.
# The success flag indicates the outcome. Output and error text are optional.
class ToolResult(BaseModel):

    call_id: str
    name: str
    success: bool
    output: str | None = None
    error: str | None = None