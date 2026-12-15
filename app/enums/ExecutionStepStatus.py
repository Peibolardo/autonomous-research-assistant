from enum import StrEnum

"""
Record the outcome of an operation eligible for persistence as an execution step.
"""
class ExecutionStepStatus(StrEnum):

    COMPLETED = "completed"
    FAILED = "failed"
