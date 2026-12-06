from openai.types.responses import ResponseInputParam
from pydantic import BaseModel, Field

from app.models.TokenUsage import TokenUsage

"""
Keep the state for a single agent run.

- input_items: Ordered model inputs, replayed output items, and tool results.
- iteration: One-based index of the current model call.
- usage: Running token totals, or None until a response reports usage.
- tool_calls_count: Number of tool calls executed in this run.
"""
class AgentState(BaseModel):

    input_items: ResponseInputParam = Field(
        default_factory=list
    )

    iteration: int = 1
    usage: TokenUsage | None = None
    tool_calls_count: int = 0


    """
    Add one model response's usage to the totals for this run.
    """
    def accumulate_usage(self, usage: TokenUsage) -> None:

        if self.usage is None:
            self.usage = TokenUsage()

        self.usage.accumulate(usage)