from pydantic import BaseModel, Field

from app.state.ExecutionState import ExecutionState
from app.state.ResearchState import ResearchState

"""
Group the execution and research state for one agent run.
"""
class AgentState(BaseModel):

    execution: ExecutionState = Field(
        default_factory=ExecutionState
    )

    research: ResearchState
