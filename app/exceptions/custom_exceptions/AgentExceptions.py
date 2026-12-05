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