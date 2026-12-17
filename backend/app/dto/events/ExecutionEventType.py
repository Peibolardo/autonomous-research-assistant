from enum import StrEnum


class ExecutionEventType(StrEnum):
    METADATA = "metadata"
    ITERATION_STARTED = "iteration_started"
    LLM_STARTED = "llm_started"
    LLM_COMPLETED = "llm_completed"
    LLM_ERROR = "llm_error"
    TOOL_STARTED = "tool_started"
    TOOL_COMPLETED = "tool_completed"
    TOOL_ERROR = "tool_error"
    CONTEXT_COMPRESSED = "context_compressed"
    EVALUATION = "evaluation"
    ARTIFACT_CREATED = "artifact_created"
    DONE = "done"
    ERROR = "error"