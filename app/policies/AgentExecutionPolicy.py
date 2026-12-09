from app.config.AgentConfig import AgentConfig
from app.exceptions.custom_exceptions.AgentExceptions import AgentTokenLimitError
from app.models.agents.AgentState import AgentState

"""
Evaluate execution budgets and decide when the agent should switch to synthesis.
"""
class AgentExecutionPolicy:

    """
    Use the same execution limits as the agent.
    """
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

    """
    Return whether executing the entire requested batch would exceed the tool-call budget.
    """
    def exceeds_tool_budget(self, state: AgentState, requested_calls: int) -> bool:

        return state.tool_calls_count + requested_calls > self.config.max_tool_calls

    """
    Check recorded usage after a model call. Usage equal to the limit is allowed.
    """
    def validate_token_budget(self, state: AgentState) -> None:

        if state.usage is not None and state.usage.total_tokens > self.config.max_total_tokens:
            raise AgentTokenLimitError("Maximum token budget exceeded.")

    """
    Require a positive remaining token budget before another model call.
    """
    def validate_remaining_token_budget(self, state: AgentState) -> None:

        if state.usage is not None and state.usage.total_tokens >= self.config.max_total_tokens:
            raise AgentTokenLimitError("No remaining token budget.")

    """
    Return whether reported usage has reached the token threshold for switching to synthesis.
    """
    def has_reached_synthesis_threshold(self, state: AgentState) -> bool:

        if state.usage is None:
            return False

        execution_threshold = self.config.max_total_tokens - self.config.synthesis_token_budget

        return state.usage.total_tokens >= execution_threshold

    """
    Check the repetition limit using completed attempts and calls admitted in this batch.
    """
    def exceeds_repetition_limit(
        self,
        state: AgentState,
        fingerprint: str,
        admitted_calls: int = 0,
    ) -> bool:

        return (
            state.get_tool_call_count(fingerprint) + admitted_calls
            >= self.config.max_identical_tool_calls
        )
