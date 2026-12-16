from enum import StrEnum

"""
Identify why an agent run stopped, including natural completion, limits, and failures.
"""
class AgentTerminationReason(StrEnum):

    NATURAL_COMPLETION = "natural_completion"
    ARTIFACT_COMPLETION = "artifact_completion"
    EVALUATION_PASSED = "evaluation_passed"

    ITERATION_LIMIT = "iteration_limit"
    TOOL_CALL_LIMIT = "tool_call_limit"
    TOKEN_LIMIT = "token_limit"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"

    REPEATED_TOOL_CALLS = "repeated_tool_calls"
    RECOVERY_LIMIT = "recovery_limit"

    LLM_FAILURE = "llm_failure"