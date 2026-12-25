from dataclasses import dataclass

from pydantic import BaseModel

"""
Pair the text returned by a tool with optional metadata for the agent.
"""
@dataclass
class ToolExecutionOutput:

    output: str
    metadata: BaseModel | None = None