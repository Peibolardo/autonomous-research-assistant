"""
Base exception for failures in the agent orchestration loop.
"""
class AgentError(Exception):
    pass

"""
Raised when the model is still requesting tools at the end of the last iteration.
"""
class AgentIterationLimitError(AgentError):
    pass

"""
Raised when a model response cannot advance the agent because its status is not completed.
"""
class AgentExecutionError(AgentError):
    pass

"""
Raised when the requested tool calls exceed the run's remaining tool-call budget.
"""
class AgentToolCallLimitError(AgentError):
    pass

"""
Raised when the run exceeds its token budget or has no tokens left for a follow-up.
"""
class AgentTokenLimitError(AgentError):
    pass

"""
Raised when the deadline for the entire agent run expires.
"""
class AgentTimeoutError(AgentError):
    pass