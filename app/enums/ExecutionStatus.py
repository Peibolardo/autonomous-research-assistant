from enum import StrEnum

"""
Identify the persisted lifecycle of one execution independently of its termination reason.
"""
class ExecutionStatus(StrEnum):

    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
