from typing import Any

from pydantic import BaseModel

"""
Confirm that the configured server responded to a tool discovery request.
"""
class MCPConnectionTestDTO(BaseModel):
    success: bool


"""
Show remote tool metadata without invoking the tool or registering it with the agent.
"""
class MCPRemoteToolDTO(BaseModel):
    name: str
    description: str | None
    input_schema: dict[str, Any]
