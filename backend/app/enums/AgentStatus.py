from enum import StrEnum

"""
Identify the current stage of an agent run or its final outcome.
"""
class AgentStatus(StrEnum):

    EXECUTION = "execution"
    SYNTHESIS = "synthesis"

    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"