from pydantic import BaseModel


# Represent a requested tool invocation. Keep the arguments as a raw JSON string
# and preserve the call ID so the result can be matched to the original request.
class ToolCall(BaseModel):
    call_id: str
    name: str
    arguments: str
