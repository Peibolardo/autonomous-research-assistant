from app.config.AgentConfig import AgentConfig
from app.exceptions.custom_exceptions.AgentExceptions import AgentTokenLimitError
from app.state.ExecutionState import ExecutionState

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
    def exceeds_tool_budget(self, state: ExecutionState, requested_calls: int) -> bool:

        return state.tool_calls_count + requested_calls > self.config.max_tool_calls

    """
    Check recorded usage after a model call. Usage equal to the limit is allowed.
    """
    def validate_token_budget(self, state: ExecutionState) -> None:

        if state.usage is not None and state.usage.total_tokens > self.config.max_total_tokens:
            raise AgentTokenLimitError("Maximum token budget exceeded.")

    """
    Require a positive remaining token budget before another model call.
    """
    def validate_remaining_token_budget(self, state: ExecutionState) -> None:

        if state.usage is not None and state.usage.total_tokens >= self.config.max_total_tokens:
            raise AgentTokenLimitError("No remaining token budget.")

    """
    Return whether reported usage has reached the token threshold for switching to synthesis.
    """
    def has_reached_synthesis_threshold(self, state: ExecutionState) -> bool:

        if state.usage is None:
            return False

        execution_threshold = self.config.max_total_tokens - self.config.synthesis_token_budget

        return state.usage.total_tokens >= execution_threshold

    """
    Check the repetition limit using completed attempts and calls admitted in this batch.
    """
    def exceeds_repetition_limit(self, state: ExecutionState, fingerprint: str, admitted_calls: int = 0) -> bool:

        return (
            state.get_tool_call_count(fingerprint) + admitted_calls
            >= self.config.max_identical_tool_calls
        )


    """
    Return the tokens left for synthesis after subtracting the run's recorded usage.
    """
    def get_remaining_synthesis_budget(self, state: ExecutionState) -> int:

        used_tokens = state.usage.total_tokens if state.usage is not None else 0
        return self.config.max_total_tokens - used_tokens


    """
    Return the tokens left for execution after reserving the configured synthesis budget.
    """
    def get_remaining_execution_budget(self, state: ExecutionState) -> int:

        return self.get_remaining_synthesis_budget(state) - self.config.synthesis_token_budget

    """
    Subtract the input estimate and safety margin from the budget and context window.
    Return the smallest of those two limits and the model's output limit.
    A result of zero or less means there is no room for output.
    """
    def calculate_available_output_tokens(
        self,
        remaining_budget: int,
        estimated_input_tokens: int,
        context_window: int,
        max_output_tokens: int,
    ) -> int:

        # Reserve the estimated input and its safety margin.
        reserved_input_tokens = (
            estimated_input_tokens
            + self.config.input_safety_margin
        )

        return min(
            remaining_budget - reserved_input_tokens,
            context_window - reserved_input_tokens,
            max_output_tokens,
        )

    """
    Allow compression when unsummarized context exists and an attempt remains.
    Consider both the configured size threshold and pressure on the next output allocation.
    """
    def should_summary_context(self, state: ExecutionState, unsummarized_tokens: int, budget_pressure: bool = False) -> bool:

        return (
            unsummarized_tokens > 0
            and state.context_compressions < self.config.max_context_compressions
            and (
                unsummarized_tokens >= self.config.context_compression_threshold
                or budget_pressure
            )
        )

    def get_remaining_tool_calls(self, state: ExecutionState,) -> int:

        return max(0, self.config.max_tool_calls - state.tool_calls_count)

    """
    Cap the next research batch by both the iteration allowance and the remaining run allowance.
    """
    def get_available_iteration_tool_calls(self, state: ExecutionState,) -> int:

        return min(self.config.max_tool_calls_per_iteration, self.get_remaining_tool_calls(state))

    """
    Distribute the batch output budget according to actual tool
    result sizes, reallocating unused capacity to larger results.
    """
    def allocate_tool_output_budget(self, output_sizes: dict[str, int],) -> dict[str, int]:

        remaining_budget = self.config.max_tool_batch_output_tokens
        remaining_tools = len(output_sizes)

        allocations: dict[str, int] = {}

        # Allocate smaller outputs first to redistribute unused capacity.
        ordered_outputs = sorted(
            output_sizes.items(),
            key=lambda item: item[1],
        )

        for call_id, output_tokens in ordered_outputs:

            available_tokens = remaining_budget // remaining_tools

            allocated_tokens = min(
                output_tokens,
                available_tokens,
                self.config.max_tool_output_tokens,
            )

            allocations[call_id] = allocated_tokens

            remaining_budget -= allocated_tokens
            remaining_tools -= 1

        return allocations
