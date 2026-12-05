from pydantic import BaseModel

from app.models.TokenUsage import TokenUsage

"""
Expose the final model response and metrics for the whole agent run.

- id: Provider ID of the final response.
- model: Model identifier reported by the provider for the final response.
- status: Provider status of the final response. A successful agent run returns completed.
- content: Text produced by the final model response.
- usage: Combined token usage from the model calls that reported it. None if no call supplied usage.
- iterations: Number of model calls made during the run, starting at 1.
- tool_calls_count: Number of tool calls executed during the run, including failed results.
- incomplete_reason: Provider reason when available. Defaults to None. The agent
  raises an error for non-completed responses.
"""
class AgentResponse(BaseModel):
    id: str
    model: str
    status: str | None
    content: str
    usage: TokenUsage | None
    iterations: int
    tool_calls_count: int
    incomplete_reason: str | None = None
