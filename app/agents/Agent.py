import logging
from typing import cast

from openai.types.responses import ResponseInputParam

from app.client.LLMClient import LLMClient
from app.config.ModelConfig import ModelConfig
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.dto.agents.AgentResponse import AgentResponse
from app.exceptions.custom_exceptions.AgentExceptions import (
    AgentExecutionError,
    AgentIterationLimitError,
)
from app.mappers.ToolMappers import ToolMappers
from app.models.LLMRequest import LLMRequest
from app.models.LLMResponse import LLMResponse
from app.models.TokenUsage import TokenUsage
from app.tools.ToolExecutor import ToolExecutor
from app.tools.ToolRegistry import ToolRegistry


class Agent:
    def __init__(
        self,
        llm_client: LLMClient,
        config: ModelConfig,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:

        self.llm_client = llm_client
        self.logger = logging.getLogger(__name__)

        # Initialize the model configuration for the agent.
        self.config = config

        # Validate the model configuration against the capabilities registry
        # to ensure compatibility.
        registry = ModelCapabilitiesRegistry()
        registry.validate_model_config(self.config)

        # Initialize the capabilities based on the configured model.
        self.capabilities = registry.get_model_capabilities(self.config.model)

        # Initialize tools executor and registry
        self.tool_registry = tool_registry
        self.tool_executor = tool_executor

        # Set the maximum iterations that the agent can do
        self.max_iterations = 10


    """
    Send the user message and available tool definitions to the model.
    Preserve response items and append tool results for subsequent requests.
    Accumulate token usage and count executed tools across model calls.
    Return a summary when the model stops requesting tools. Raise if the model
    returns a non-completed status or the loop reaches its iteration limit.
    """
    async def run(self, message: str) -> AgentResponse:

        input_items: ResponseInputParam = [
            {
                "role": "user",
                "content": message,
            }
        ]

        # Initialize the count of usage and tools called
        accumulated_usage: TokenUsage | None = None
        tool_calls_count = 0

        # Get all tools registered
        tools = self.tool_registry.get_definitions()

        for iteration in range(1, self.max_iterations + 1):

            self.logger.info("Starting Iteration number %d", iteration)

            request = LLMRequest(
                config=self.config,
                input=input_items,
                tools=tools,
            )

            response = await self.llm_client.generate(request)

            if response.usage is not None:

                if accumulated_usage is None:
                    accumulated_usage = TokenUsage()

                accumulated_usage.accumulate(response.usage)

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
                    iteration,
                )
                # Build the Agent Response
                return self.build_agent_response(
                    response=response,
                    usage=accumulated_usage,
                    iterations=iteration,
                    tool_calls_count=tool_calls_count,
                )

            # Stop before executing tools whose results cannot be sent back to the model.
            if iteration == self.max_iterations:
                break

            # Replay the output items as request dictionaries, including reasoning items.
            output_items = [
                item.model_dump(mode="json", exclude_unset=True)
                for item in response.output_items
            ]
            input_items.extend(cast(ResponseInputParam, output_items))

            # Execute all requested tools
            for tool_call in response.tool_calls:

                result = await self.tool_executor.execute_tool(tool_call)

                tool_calls_count += 1

                # Map internal result to an input item
                tool_output = ToolMappers.map_tool_result(result)

                input_items.append(tool_output)

        self.logger.warning("Agent reached its iteration limit of %d", self.max_iterations)
        raise AgentIterationLimitError(
            f"Agent exceeded its limit of {self.max_iterations} iterations."
            )

    """
    Helper to build AgentResponse DTO
    Combine the final model response with the usage and tool counters from the run.
    """
    @staticmethod
    def build_agent_response(
        response: LLMResponse,
        usage: TokenUsage | None,
        iterations: int,
        tool_calls_count: int,
    ) -> AgentResponse:

        return AgentResponse(
            id=response.id,
            model=response.model,
            status=response.status,
            content=response.output_text,
            usage=usage,
            iterations=iterations,
            tool_calls_count=tool_calls_count,
            incomplete_reason=response.incomplete_reason,
        )
