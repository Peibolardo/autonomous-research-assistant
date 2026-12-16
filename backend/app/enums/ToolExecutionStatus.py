from enum import StrEnum


class ToolExecutionStatus(StrEnum):

    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"