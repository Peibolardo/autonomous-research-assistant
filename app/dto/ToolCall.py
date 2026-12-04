from pydantic import BaseModel


'''
Represent a requested tool invocation. Keep the arguments as raw JSON for
the executor to validate and preserve the call ID to correlate the result.
'''
class ToolCall(BaseModel):
    call_id: str
    name: str
    arguments: str
