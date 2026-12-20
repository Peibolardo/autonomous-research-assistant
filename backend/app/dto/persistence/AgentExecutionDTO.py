from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, NonNegativeInt

from app.dto.metrics.TimeDistribution import TimeDistribution
from app.dto.metrics.TokenUsage import TokenUsage
from app.dto.metrics.ToolExecutionCount import ToolExecutionCount
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.enums.ExecutionStatus import ExecutionStatus

"""
Expose an execution record and its run-level metrics without loading child relationships.
"""
class AgentExecutionDTO(BaseModel):

    id: UUID
    session_id: UUID
    request_message: str
    final_response: str | None
    model: str
    status: ExecutionStatus
    termination_reason: AgentTerminationReason | None
    iterations: NonNegativeInt
    context_compressions: NonNegativeInt
    tool_calls_count: NonNegativeInt
    token_usage: TokenUsage | None
    execution_times: TimeDistribution
    tool_execution_count: ToolExecutionCount
    research_summary: str | None
    total_execution_time: float | None
    created_at: datetime
    completed_at: datetime | None
