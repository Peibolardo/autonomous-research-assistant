from pydantic import BaseModel

from app.enums.ToolExecutionStatus import ToolExecutionStatus


class ToolExecutionMetrics(BaseModel):

    call_id: str
    name: str
    iteration: int
    success: bool
    status: ToolExecutionStatus
    execution_time: float | None = None