from openai.types.responses import ResponseInputParam
from pydantic import BaseModel, Field

from app.models.TokenUsage import TokenUsage


class AgentState(BaseModel):

    input_items: ResponseInputParam = Field(
        default_factory=list
    )

    iteration: int = 1
    usage: TokenUsage | None = None
    tool_calls_count: int = 0


def accumulate_usage(self, usage: TokenUsage) -> None:

    if self.usage is None:
        self.usage = TokenUsage()

    self.usage.accumulate(usage)