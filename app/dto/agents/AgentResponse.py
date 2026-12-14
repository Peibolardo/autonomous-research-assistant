from pydantic import BaseModel, Field

from app.dto.metrics.TimeDistribution import TimeDistribution
from app.dto.metrics.TokenUsage import TokenUsage
from app.dto.metrics.ToolExecutionCount import ToolExecutionCount
from app.dto.metrics.ToolExecutionMetric import ToolExecutionMetrics
from app.enums.AgentStatus import AgentStatus
from app.enums.AgentTerminationReason import AgentTerminationReason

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
- tool_execution_count: Tool outcomes grouped by status, including rejected calls.
- total_execution_time: Elapsed wall time for the whole run, in seconds.
- execution_times: Time spent on model calls, tool batches, and other work, in seconds.
- tool_executions: Observed tool outcomes with per-call timing when available.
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
    context_compressions: int = 0
    tool_calls_count: int = 0
    research_summary: str | None = None

    tool_execution_count: ToolExecutionCount

    incomplete_reason: str | None = None

    total_execution_time: float
    execution_times: TimeDistribution

    tool_executions: list[ToolExecutionMetrics] = Field(
        default_factory=list
    )