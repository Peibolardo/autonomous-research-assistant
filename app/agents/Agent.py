import asyncio
import logging
from typing import cast

from openai.types.responses import ResponseInputParam

from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.dto.agents.AgentResponse import AgentResponse
from app.exceptions.custom_exceptions.AgentExceptions import (
    AgentExecutionError,
    AgentIterationLimitError,
    AgentTimeoutError,
    AgentTokenLimitError,
    AgentToolCallLimitError,
)
from app.mappers.ToolMappers import ToolMappers
from app.models.AgentState import AgentState
from app.models.LLMRequest import LLMRequest
from app.models.LLMResponse import LLMResponse
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry


class Agent:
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

            self.logger.warning(
                "Agent execution timed out at iteration %d",
                state.iteration,
            )

            raise AgentTimeoutError(
                "Agent execution timed out."
            ) from exc


    """
    Send the user message and available tool definitions to the model.
    Preserve response items and append tool results for subsequent requests.
    Accumulate token usage and count executed tools across model calls.
    Return a summary when the model stops requesting tools. Raise if the model
    returns a non-completed status or the loop reaches its iteration limit.
    Check the remaining token and tool-call budgets before dispatching tools.
    """
    async def _execute_loop(self, state: AgentState) -> AgentResponse:

        # Get all tools registered
        tools = self.tool_registry.get_definitions()

        max_iterations = self.agent_config.max_iterations

        for iteration in range(1, max_iterations + 1):

            state.iteration = iteration

            self.logger.info("Starting Iteration number %d", state.iteration)

            request = LLMRequest(
                config=self.model_config,
                input=state.input_items,
                tools=tools,
            )

            response = await self.llm_client.generate(request)

            # Check if receiving the usage
            if response.usage is not None:
                state.accumulate_usage(response.usage)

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

            # Successful agent termination
            if not response.tool_calls:
                self.logger.info(
                    "Agent completed after %d iterations",
                    state.iteration,
                )
                # Build the Agent Response
                return self.build_agent_response(
                    response=response,
                    state=state
                )

            # Stop before executing tools whose results cannot be sent back to the model.
            if state.iteration == max_iterations:
                break

            # Validate remaining resources.
            self.validate_remaining_token_budget(state)
            self.validate_tool_budget(state, len(response.tool_calls))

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

                # Map internal result to an input item
                tool_output = ToolMappers.map_tool_result(result)

                state.input_items.append(tool_output)

        self.logger.warning("Agent reached its iteration limit of %d", max_iterations)
        raise AgentIterationLimitError(
            f"Agent exceeded its limit of {max_iterations} iterations."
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
            status=response.status,
            content=response.output_text,
            usage=state.usage,
            iterations=state.iteration,
            tool_calls_count=state.tool_calls_count,
            incomplete_reason=response.incomplete_reason,
        )


    """
    Check that the entire requested batch fits within the run's tool-call budget.
    """
    def validate_tool_budget(
        self,
        state: AgentState,
        requested_calls: int,
    ) -> None:

        if state.tool_calls_count + requested_calls > self.agent_config.max_tool_calls:
            raise AgentToolCallLimitError("Maximum tool call budget exceeded.")


    """
    Check whether recorded usage exceeds the run's configured token budget.
    """
    def validate_token_budget(self, state: AgentState) -> None:

        if (
            state.usage is not None
            and state.usage.total_tokens > self.agent_config.max_total_tokens
        ):
            raise AgentTokenLimitError("Maximum token budget exceeded.")


    """
    Require a positive remaining token budget before a turn that needs tool results.
    """
    def validate_remaining_token_budget(self, state: AgentState) -> None:

        if (
            state.usage is not None
            and state.usage.total_tokens >= self.agent_config.max_total_tokens
        ):
            raise AgentTokenLimitError("No remaining token budget.")
