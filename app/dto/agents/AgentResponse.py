from pydantic import BaseModel

from app.enums.AgentStatus import AgentStatus
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.models.agents.TimeDistribution import TimeDistribution
from app.models.TokenUsage import TokenUsage

"""
Expose the outcome of an agent run, its final model response, and its metrics.

- id: Provider ID of the final response.
- model: Model identifier reported by the provider for the final response.
- status: Agent outcome. Natural completion is completed; early synthesis is partial.
- termination_reason: Why tool-enabled execution ended, when recorded.
- llm_status: Provider status of the final model response.
- content: Text produced by the final model response.
- usage: Combined token usage from calls that reported it, including synthesis.
  None if no call supplied usage.
- iterations: Final one-based iteration number, including a synthesis turn if used.
- tool_calls_count: Number of tool calls executed during the run, including failed results.
- incomplete_reason: Provider reason if the final response was incomplete. Defaults to None.
"""
class AgentResponse(BaseModel):

    id: str
    model: str

    status: AgentStatus
    termination_reason: AgentTerminationReason | None

    llm_status: str | None

    content: str
    usage: TokenUsage | None
    iterations: int

    tool_calls_count: int
    sucessful_tools: int | None
    failed_tools: int | None

    incomplete_reason: str | None = None

    total_execution_time: float | None = None
    execution_times: TimeDistribution |None
    
    def set_total_tools(self) -> None:
        
      self.tool_calls_count = self.sucessful_tools + self.failed_tools

    def set_total_execution_time(self) -> None:
        
      self.total_execution_time = self.execution_times.llm_execution_time + self.execution_times.tools_execution_time + self.execution_times.overhead_execution_time