import asyncio
import logging
from pathlib import Path
from typing import cast

from openai.types.responses import ResponseInputParam

from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.dto.agents.AgentResponse import AgentResponse
from app.enums.AgentStatus import AgentStatus
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.exceptions.custom_exceptions.AgentExceptions import (
    AgentExecutionError,
    AgentIterationLimitError,
    AgentTimeoutError,
    AgentTokenLimitError,
)
from app.mappers.ToolMappers import ToolMappers
from app.models.AgentState import AgentState
from app.models.LLMRequest import LLMRequest
from app.models.LLMResponse import LLMResponse
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry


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

        # Initialize tools executor and registry
        self.tool_registry = tool_registry
        self.tool_executor = tool_executor

        # Keep the agent execution limits supplied at startup.
        self.agent_config = agent_config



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

        timeout = asyncio.timeout(
            self.agent_config.timeout_seconds
        )

        try:
            async with timeout:
                return await self._execute_loop(state)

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


    """
    Send the user message and available tool definitions to the model.
    Preserve response items and append tool results for subsequent requests.
    Accumulate token usage and count executed tools across model calls.
    Return on natural completion, or use the reserved synthesis call when
    a tool-call, token, or iteration limit ends tool-enabled execution.
    Raise if a model response fails or the remaining budget blocks synthesis.
    """
    async def _execute_loop(self, state: AgentState) -> AgentResponse:

        # Reserve one model invocation for final synthesis.
        execution_limit = self.agent_config.max_iterations - 1

        # Get all tools registered
        tools = self.tool_registry.get_definitions()

        max_iterations = self.agent_config.max_iterations

        for iteration in range(1, execution_limit + 1):

            self.validate_remaining_token_budget(state)

            state.iteration = iteration

            self.logger.info("Starting Iteration number %d", state.iteration)

            # Keep per-turn instructions out of the replayed conversation history.
            input_items = state.input_items.copy()

            # Add the pre-synthesis instruction on the last tool-enabled turn.
            if state.iteration == execution_limit:
                input_items.append({
                    "role": "developer",
                    "content": self.PRE_SYNTHESIS_PROMPT,
                })

            request = LLMRequest(
                config=self.model_config,
                input=input_items,
                tools=tools,
            )

            response = await self.llm_client.generate(request)

            # Add reported usage to the run totals.
            if response.usage is not None:
                state.accumulate_usage(response.usage)

            self.exceed_token_budget(state)

            # Validate response status
            if response.status != "completed":
                self.logger.error(
                    "LLM response incomplete or failed | "
                    "status=%s | reason=%s",
                    response.status,
                    response.incomplete_reason,
                )
                raise AgentExecutionError(
                    f"LLM response status: {response.status}"
                )

            # Check natural completion inside the iterations
            if not response.tool_calls:

                self.logger.info("Agent completed after %d iterations",state.iteration)

                state.status = AgentStatus.COMPLETED
                state.termination_reason = (
                    AgentTerminationReason.NATURAL_COMPLETION
                )

                # Build the Agent Response
                return self.build_agent_response(
                    response=response,
                    state=state
                )

            # Switch to synthesis when the run reaches the reserved token threshold.
            if self.should_synthesize(state):
                return await self._synthesize(
                    state,
                    AgentTerminationReason.TOKEN_LIMIT,
                )

            # Switch to synthesis if the next batch exceeds the remaining tool-call budget.
            if self.validate_tool_budget(state, len(response.tool_calls)):
                return await self._synthesize(
                    state,
                    AgentTerminationReason.TOOL_CALL_LIMIT,
                )

            # Replay the output items as request dictionaries, including reasoning items.
            output_items = [
                item.model_dump(mode="json", exclude_unset=True)
                for item in response.output_items
            ]
            state.input_items.extend(cast(ResponseInputParam, output_items))

            # Execute all requested tools
            for tool_call in response.tool_calls:

                result = await self.tool_executor.execute_tool(tool_call)

                state.tool_calls_count += 1

                # Map internal result to an input item for the LLM
                tool_output = ToolMappers.map_tool_result(result)

                state.input_items.append(tool_output)

        self.logger.warning("Agent reached its iteration limit of %d", max_iterations)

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
    ) -> AgentResponse:

        # Validate that synthesis is still possible.
        self.validate_remaining_token_budget(state)

        if state.iteration >= self.agent_config.max_iterations:
            raise AgentIterationLimitError(
                "No remaining iteration for synthesis."
            )

        # Update execution state.
        state.status = AgentStatus.SYNTHESIS
        state.termination_reason = reason
        state.iteration += 1

        self.logger.info(
            "Starting synthesis | iteration=%d | reason=%s",
            state.iteration,
            reason,
        )

        # Prepare the synthesis context.
        input_items = state.input_items.copy()

        input_items.append({
            "role": "developer",
            "content": (
                self.SYNTHESIS_PROMPT
                + f"\nTermination reason: {reason.value}"
            ),
        })

        request = LLMRequest(
            config=self.model_config,
            input=input_items,
            tools=[],
        )

        response = await self.llm_client.generate(request)

        if response.usage is not None:
            state.accumulate_usage(response.usage)

        self.exceed_token_budget(state)

        if response.status != "completed":
            raise AgentExecutionError(
                f"Synthesis response status: {response.status}"
            )

        if response.tool_calls:
            raise AgentExecutionError(
                "Unexpected tool calls during synthesis."
            )

        state.status = AgentStatus.PARTIAL

        return self.build_agent_response(
            response=response,
            state=state,
        )


    """
    Helper to build AgentResponse DTO
    Combine the final model response with the usage and tool counters from the run.
    """
    @staticmethod
    def build_agent_response(
        response: LLMResponse,
        state: AgentState,
    ) -> AgentResponse:

        return AgentResponse(
            id=response.id,
            model=response.model,
            status=state.status,
            termination_reason=state.termination_reason,
            llm_status=response.status,
            content=response.output_text,
            usage=state.usage,
            iterations=state.iteration,
            tool_calls_count=state.tool_calls_count,
            incomplete_reason=response.incomplete_reason,
        )


    """
    Return whether the requested batch exceeds the remaining tool-call budget.
    """
    def validate_tool_budget(
        self,
        state: AgentState,
        requested_calls: int,
    ) -> bool:

        return (
            state.tool_calls_count + requested_calls > self.agent_config.max_tool_calls
        )


    """
    Check whether recorded usage exceeds the run's configured token budget.
    """
    def exceed_token_budget(self, state: AgentState) -> None:

        if (
            state.usage is not None
            and state.usage.total_tokens > self.agent_config.max_total_tokens
        ):
            raise AgentTokenLimitError("Maximum token budget exceeded.")


    """
    Require a positive remaining token budget before another model call.
    """
    def validate_remaining_token_budget(self, state: AgentState) -> None:

        if (
            state.usage is not None
            and state.usage.total_tokens >= self.agent_config.max_total_tokens
        ):
            raise AgentTokenLimitError("No remaining token budget.")


    """
    Check whether usage has reached the threshold for switching to synthesis.
    """
    def should_synthesize(self, state: AgentState) -> bool:

        if state.usage is None:
            return False

        execution_threshold = (
            self.agent_config.max_total_tokens
            - self.agent_config.synthesis_token_budget
        )

        return state.usage.total_tokens >= execution_threshold
