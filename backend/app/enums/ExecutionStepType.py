from enum import StrEnum


class ExecutionStepType(StrEnum):

    LLM_INVOCATION = "llm_invocation"
    TOOL_EXECUTION = "tool_execution"
    CONTEXT_COMPRESSION = "context_compression"
    SYNTHESIS = "synthesis"
    EVALUATION = "evaluation"