from openai.types.responses import ResponseInputParam
from pydantic import BaseModel, Field

from app.enums.AgentStatus import AgentStatus
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.models.metrics.TimeDistribution import TimeDistribution
from app.models.metrics.TokenUsage import TokenUsage
from app.models.metrics.ToolExecutionCount import ToolExecutionCount
from app.models.metrics.ToolExecutionMetric import ToolExecutionMetrics

"""
Keep the state for a single agent run.

- input_items: Ordered model inputs, replayed output items, and tool results.
- iteration: One-based index of the current model call.
- usage: Running token totals, or None until a response reports usage.
- tool_calls_count: Number of tool calls executed in this run.
- tool_call_history: Execution count for each tool fingerprint in this run.
- status: Current lifecycle stage or outcome. Defaults to execution.
- termination_reason: Why the run ended, once a reason has been recorded.
- execution_times and total_time: Timing for this run, in seconds.
- tool_execution_count and tool_executions: Observed outcomes and their counts.
"""
class AgentState(BaseModel):

    input_items: ResponseInputParam = Field(
        default_factory=list
    )

    iteration: int = 1
    usage: TokenUsage | None = None
    tool_calls_count: int = 0
    status: AgentStatus = AgentStatus.EXECUTION
    termination_reason: AgentTerminationReason | None = None

    tool_call_history: dict[str, int] = Field(
        default_factory=dict
    )

    execution_times: TimeDistribution = Field(
        default_factory=TimeDistribution
    )

    tool_execution_count: ToolExecutionCount = Field(
        default_factory=ToolExecutionCount
    )

    total_time: float = 0.0

    tool_executions: list[ToolExecutionMetrics] = Field(
        default_factory=list
    )

    """
    Add one model response's usage to the totals for this run.
    """
    def accumulate_usage(self, usage: TokenUsage) -> None:

        if self.usage is None:
            self.usage = TokenUsage()

        self.usage.accumulate(usage)

    """
    Return how many times this fingerprint has been executed in the run.
    """
    def get_tool_call_count(self, fingerprint: str) -> int:

        return self.tool_call_history.get(fingerprint, 0)


    """
    Record an execution attempt for this fingerprint.
    """
    def register_tool_call(self, fingerprint: str) -> None:

        self.tool_call_history[fingerprint] = (
            self.get_tool_call_count(fingerprint) + 1
        )

    """
    Record the metric and increment its outcome counter together.
    """
    def register_tool_execution(self, metric: ToolExecutionMetrics) -> None:
        self.tool_executions.append(metric)
        self.tool_execution_count.register_outcome(metric.status)

    """
    Record total wall time and calculate overhead before building the response.
    """
    def finalize_timing(self, total_time: float) -> None:

        self.total_time = total_time

        self.execution_times.calculate_overhead(
            total_time
        )