import asyncio
import logging
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import cast

from openai.types.responses import ResponseInputParam

from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.dto.agents.AgentResponse import AgentResponse
from app.dto.tools.ToolCall import ToolCall
from app.enums.AgentStatus import AgentStatus
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.enums.ToolExecutionStatus import ToolExecutionStatus
from app.exceptions.custom_exceptions.AgentExceptions import (
    AgentExecutionError,
    AgentIterationLimitError,
    AgentTimeoutError,
    AgentTokenLimitError,
)
from app.infraestructure.TokenEstimator import TokenEstimator
from app.mappers.AgentMappers import AgentMappers
from app.mappers.ToolMappers import ToolMappers
from app.models.agents.AgentState import AgentState
from app.models.llms.LLMRequest import LLMRequest
from app.models.llms.LLMResponse import LLMResponse
from app.models.ToolBatch import ToolBatch
from app.policies.AgentExecutionPolicy import AgentExecutionPolicy
from app.tools.ToolBatchExecutor import ToolBatchExecutor
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry
from app.tools.ToolUtils import ToolUtils


class Agent:

    # Resolve the prompts relative to the application package.
    PROMPTS_DIR = (
        Path(__file__).resolve().parent.parent / "prompts"
    )

    # Give the model one last tool-enabled turn to gather essential information.
    PRE_SYNTHESIS_PROMPT = (
        PROMPTS_DIR / "pre_synthesis_prompt.txt"
    ).read_text(encoding="utf-8").strip()

    # Instructions reserved for the final synthesis call.
    SYNTHESIS_PROMPT = (
        PROMPTS_DIR / "synthesis_prompt.txt"
    ).read_text(encoding="utf-8").strip()

    # Warn the model on the next tool-enabled turn after blocking a repeated call.
    REPETITION_WARNING_PROMPT = (
        PROMPTS_DIR / "repetition_warning_prompt.txt"
    ).read_text(encoding="utf-8").strip()

    def __init__(
        self,
        llm_client: LLMClient,
        config: ModelConfig,
        agent_config: AgentConfig,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:

        self.llm_client = llm_client
        self.logger = logging.getLogger(__name__)

        # Initialize the model configuration for the agent.
        self.model_config = config

        # Validate the model configuration against the capabilities registry
        # to ensure compatibility.
        registry = ModelCapabilitiesRegistry()
        registry.validate_model_config(self.model_config)

        # Initialize the capabilities based on the configured model.
        self.capabilities = registry.get_model_capabilities(self.model_config.model)

        # Keep the tool registry and use the shared executor for each admitted batch.
        self.tool_registry = tool_registry
        self.tool_batch_executor = ToolBatchExecutor(tool_executor)

        # Keep the agent execution limits supplied at startup.
        self.agent_config = agent_config

        # Initialize policy to have the checks
        self.execution_policy = AgentExecutionPolicy(agent_config)

        # Initialize the tokenizer for the configured model.
        self.token_estimator = TokenEstimator(self.model_config.model)


    """
    Create fresh run state and execute the agent within its configured deadline.
    Translate expiration of that deadline into AgentTimeoutError. Timeouts from
    underlying operations propagate when the run deadline has not expired.
    """
    async def run(self, message: str) -> AgentResponse:

        # Initialize the agent state
        state = AgentState(
            input_items=[
                {
                    "role": "user",
                    "content": message,
                }
            ]
        )

        timeout = asyncio.timeout(self.agent_config.timeout_seconds)
        start_time = perf_counter()

        try:
            async with timeout:
                response = await self._execute_loop(state)

        except TimeoutError as exc:

            if not timeout.expired():
                raise

            state.status = AgentStatus.FAILED
            state.termination_reason = AgentTerminationReason.TIMEOUT

            self.logger.warning(
                "Agent execution timed out at iteration %d",
                state.iteration,
            )

            raise AgentTimeoutError(
                "Agent execution timed out."
            ) from exc

        except AgentTokenLimitError:
            state.status = AgentStatus.FAILED
            state.termination_reason = AgentTerminationReason.TOKEN_LIMIT
            raise

        except AgentIterationLimitError:
            state.status = AgentStatus.FAILED
            state.termination_reason = AgentTerminationReason.ITERATION_LIMIT
            raise

        except AgentExecutionError:
            state.status = AgentStatus.FAILED
            state.termination_reason = AgentTerminationReason.LLM_FAILURE
            raise

        finally:
            state.finalize_timing(
                perf_counter() - start_time
            )
        self.logger.info(
            "Agent execution finished | "
            "status=%s | "
            "reason=%s | "
            "iterations=%d | "
            "tools=%d | "
            "total_time=%.3fs | "
            "llm_time=%.3fs | "
            "tools_time=%.3fs | "
            "overhead_time=%.3fs",
            state.status,
            state.termination_reason,
            state.iteration,
            state.tool_execution_count.total_tools,
            state.total_time,
            state.execution_times.llm_execution_time,
            state.execution_times.tools_execution_time,
            state.execution_times.overhead_execution_time,
        )

        return AgentMappers.build_agent_response(response=response, state=state)


    """
    Send the user message and available tool definitions to the model.
    Preserve response items and append tool results for subsequent requests.
    Accumulate usage and execute each admitted tool batch within the configured limits.
    Return on natural completion, or use the reserved synthesis call when
    a tool-call, token, or iteration limit ends tool-enabled execution.
    Raise if a model response fails or the remaining budget blocks synthesis.
    """
    async def _execute_loop(self, state: AgentState) -> LLMResponse:

        # Reserve one model invocation for final synthesis.
        execution_limit = self.agent_config.max_iterations - 1

        # Get all tools registered
        tools = self.tool_registry.get_definitions()

        # Initialize the tool repetition flag
        repetition_detected = False

        for iteration in range(1, execution_limit + 1):

            self.execution_policy.validate_remaining_token_budget(state)

            state.iteration = iteration

            self.logger.info("Starting Iteration number %d", state.iteration)

            # Keep per-turn instructions out of the replayed conversation history.
            input_items = state.input_items.copy()

            # Warn the model about repetitions from the previous batch.
            if repetition_detected:
                input_items.append({
                    "role": "developer",
                    "content": self.REPETITION_WARNING_PROMPT,
                })

                repetition_detected = False

            # Add the pre-synthesis instruction on the last tool-enabled turn.
            if state.iteration == execution_limit:
                input_items.append({
                    "role": "developer",
                    "content": self.PRE_SYNTHESIS_PROMPT,
                })

            # Estimate from the input items before request validation wraps nested lists.
            estimated_input_tokens = self.token_estimator.estimate_request_tokens(
                self.model_config.system_prompt,
                input_items,
                tools,
            )

            request = LLMRequest(
                config=self.model_config,
                input=input_items,
                tools=tools,
            )

            # Call the AI Client with the request
            response = await self.llm_client.generate(request)

            state.execution_times.llm_execution_time += (
                response.execution_time
            )

            # Add reported usage to the run totals.
            if response.usage is not None:
                state.accumulate_usage(response.usage)

            self.execution_policy.validate_token_budget(state)

            # Validate response status
            if response.status != "completed":
                self.logger.error(
                    "LLM response incomplete or failed | status=%s | reason=%s",
                    response.status,
                    response.incomplete_reason,
                )
                raise AgentExecutionError(f"LLM response status: {response.status}")

            # Check natural completion inside the iterations
            if not response.tool_calls:

                self.logger.info("Agent completed after %d iterations", state.iteration)

                # Compare the estimate with provider usage when it is available.
                state.status = AgentStatus.COMPLETED
                state.termination_reason = AgentTerminationReason.NATURAL_COMPLETION

                return response

            # Switch to synthesis when the run reaches the reserved token threshold.
            if self.execution_policy.has_reached_synthesis_threshold(state):
                return await self._synthesize(
                    state,
                    AgentTerminationReason.TOKEN_LIMIT,
                )

            # Creates the tool batch and separate between executed and rejected based on repetition
            batch = self._prepare_tool_batch(state, response.tool_calls)

            # Count only admitted calls toward the execution budget.
            if self.execution_policy.exceeds_tool_budget(state, len(batch.allowed_calls)):
                return await self._synthesize(
                    state,
                    AgentTerminationReason.TOOL_CALL_LIMIT,
                )

            # Replay the output items before appending their matching tool results.
            output_items = [
                item.model_dump(mode="json", exclude_unset=True)
                for item in response.output_items
            ]
            state.input_items.extend(cast(ResponseInputParam, output_items))

            batch_start = perf_counter() if batch.allowed_calls else None

            try:
                executed_results = await self.tool_batch_executor.execute_batch(
                    batch.allowed_calls, self.agent_config.max_concurrent_tool_calls
                )
            finally:
                # Measure batch wall time only when at least one call was admitted.
                if batch_start is not None:
                    state.execution_times.tools_execution_time += perf_counter() - batch_start

            # Register tools into the tool count
            for tool_call in batch.allowed_calls:
                state.register_tool_call(ToolUtils.get_tool_fingerprint(tool_call))

            state.tool_calls_count += len(executed_results)

            # Merge rejected tool with executed ones to avoid collision in iteration
            results_by_call_id = batch.rejected_results | {
                result.call_id: result for result in executed_results
            }

            for tool_call in response.tool_calls:

                result = results_by_call_id[tool_call.call_id]

                if tool_call.call_id in batch.rejected_results:

                    status = ToolExecutionStatus.REJECTED

                elif result.success:

                    status = ToolExecutionStatus.COMPLETED

                else:

                    status = ToolExecutionStatus.FAILED

                metric = ToolMappers.map_tool_metrics(
                    result=result,
                    iteration=state.iteration,
                    status=status,
                )

                state.register_tool_execution(metric)

                state.input_items.append(
                    ToolMappers.map_tool_result(result)
                )

            repetition_detected = batch.repetition_detected

        self.logger.warning("Agent reached its iteration limit of %d", execution_limit)

        return await self._synthesize(
                state,
                AgentTerminationReason.ITERATION_LIMIT,
            )


    """
    Use the reserved model call to synthesize the gathered information without tools.
    Record why execution ended and return a partial result if synthesis completes.
    """
    async def _synthesize(
        self,
        state: AgentState,
        reason: AgentTerminationReason,
    ) -> LLMResponse:

        # Validate that synthesis is still possible.
        self.execution_policy.validate_remaining_token_budget(state)

        if state.iteration >= self.agent_config.max_iterations:
            raise AgentIterationLimitError("No remaining iteration for synthesis.")

        # Update execution state.
        state.status = AgentStatus.SYNTHESIS
        state.termination_reason = reason
        state.iteration += 1

        self.logger.info("Starting synthesis | iteration=%d | reason=%s",state.iteration, reason)

        # Prepare the synthesis context.
        input_items = state.input_items.copy()

        input_items.append({
            "role": "developer",
            "content": (
                self.SYNTHESIS_PROMPT
                + f"\nTermination reason: {reason.value}"
            ),
        })

        estimated_input_tokens = (
            self.token_estimator.estimate_request_tokens(
                self.model_config.system_prompt,
                input_items,
                [],
            )
        )

        request = LLMRequest(
            config=self.model_config,
            input=input_items,
            tools=[],
        )

        response = await self.llm_client.generate(request)

        state.execution_times.llm_execution_time += (
            response.execution_time
        )

        if response.usage is not None:
            state.accumulate_usage(response.usage)

        self.execution_policy.validate_token_budget(state)

        if response.status != "completed":
            raise AgentExecutionError(f"Synthesis response status: {response.status}")

        if response.tool_calls:
            raise AgentExecutionError("Unexpected tool calls during synthesis.")

        state.status = AgentStatus.PARTIAL

        return response

    """
    Admit calls in request order and block repetitions before changing run counters.
    """
    def _prepare_tool_batch(self, state: AgentState, tool_calls: list[ToolCall]) -> ToolBatch:
        batch = ToolBatch()
        admitted_counts: Counter[str] = Counter()

        for tool_call in tool_calls:
            fingerprint = ToolUtils.get_tool_fingerprint(tool_call)
            if self.execution_policy.exceeds_repetition_limit(
                state, fingerprint, admitted_counts[fingerprint]
            ):
                batch.rejected_results[tool_call.call_id] = (ToolUtils.build_repetition_result(tool_call))
            else:
                batch.allowed_calls.append(tool_call)
                admitted_counts[fingerprint] += 1

        return batch

    """
    Compare estimated input tokens against actual provider usage.
    """
    def _log_token_estimation(
        self,
        estimated_input_tokens: int,
        response: LLMResponse,
        iteration: int,
    ) -> None:

        if response.usage is None:
            return

        actual_input_tokens = response.usage.input_tokens

        difference = estimated_input_tokens - actual_input_tokens

        relative_error = (
            difference / actual_input_tokens * 100
            if actual_input_tokens > 0
            else 0.0
        )

        self.logger.info(
            "Token estimation | iteration=%d | "
            "estimated=%d | actual=%d | "
            "difference=%d | error=%.2f%%",
            iteration,
            estimated_input_tokens,
            actual_input_tokens,
            difference,
            relative_error,
        )
