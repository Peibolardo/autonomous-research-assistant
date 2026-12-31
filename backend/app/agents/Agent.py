import asyncio
import logging
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Literal, cast
from uuid import UUID

from openai.types.responses import FunctionToolParam, ResponseInputParam
from pydantic import ValidationError

from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.EvaluationConfig import EvaluationConfig
from app.config.ModelConfig import ModelConfig
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.dto.agents.AgentResponse import AgentResponse
from app.dto.evaluation.EvaluationContext import EvaluationContext
from app.dto.evaluation.EvaluationResult import EvaluationResult
from app.dto.llms.LLMRequest import LLMRequest
from app.dto.llms.LLMResponse import LLMResponse
from app.dto.llms.SynthesisResult import SynthesisResult
from app.dto.tools.ToolBatch import ToolBatch
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.enums.AgentStatus import AgentStatus
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.enums.ExecutionStepType import ExecutionStepType
from app.enums.ToolExecutionStatus import ToolExecutionStatus
from app.exceptions.custom_exceptions.AgentExceptions import (
    AgentExecutionError,
    AgentIterationLimitError,
    AgentTimeoutError,
    AgentTokenLimitError,
)
from app.exceptions.custom_exceptions.LLMExceptions import (
    LLMConnectionError,
    LLMProviderError,
    LLMRateLimitError,
)
from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.infraestructure.EvaluationService import EvaluationService
from app.infraestructure.PublisherService import PublisherService
from app.infraestructure.SummaryService import SummaryService
from app.infraestructure.TokenEstimator import TokenEstimator
from app.mappers.AgentMappers import AgentMappers
from app.mappers.ToolMappers import ToolMappers
from app.mcp.client.MCPClient import MCPClient
from app.policies.AgentExecutionPolicy import AgentExecutionPolicy
from app.state.AgentState import AgentState
from app.state.ExecutionState import ExecutionState
from app.state.ResearchState import ResearchState
from app.tools.implementations.mcp_discovery.MCPDiscoveryMetadata import MCPDiscoveryMetadata
from app.tools.implementations.mcp_discovery.MCPDiscoveryTool import MCPDiscoveryTool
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

    """
    Keep the LLM and MCP clients and initialize the model and execution settings.
    """
    def __init__(
        self,
        llm_client: LLMClient,
        mcp_client: MCPClient,
        config: ModelConfig,
        agent_config: AgentConfig,
    ) -> None:

        self.llm_client = llm_client
        self.mcp_client = mcp_client
        self.logger = logging.getLogger(__name__)

        # Initialize the model configuration for the agent.
        self.model_config = config

        # Validate the model configuration against the capabilities registry
        # to ensure compatibility.
        registry = ModelCapabilitiesRegistry()
        registry.validate_model_config(self.model_config)

        # Initialize the capabilities based on the configured model.
        self.capabilities = registry.get_model_capabilities(self.model_config.model)

        # Keep the agent execution limits supplied at startup.
        self.agent_config = agent_config

        # Initialize policy to have the checks
        self.execution_policy = AgentExecutionPolicy(agent_config)

        # Initialize the tokenizer for the configured model.
        self.token_estimator = TokenEstimator(self.model_config.model)

        # Reuse the model client and run settings when compressing research context.
        self.summary_service = SummaryService(
            self.llm_client, self.model_config, self.agent_config,
        )

        # Initialize the evaluator
        self.evaluation_config = EvaluationConfig()
        self.evaluation_service = EvaluationService(
            llm_client=self.llm_client,
            evaluation_config=self.evaluation_config,
            model_config=self.model_config,
            estimator=self.token_estimator,
            agent_config=self.agent_config,
        )


    """
    Create fresh run state and execute the agent within its configured deadline.
    Use the supplied registry for the tools available during this run.
    Translate expiration of that deadline into AgentTimeoutError. Timeouts from
    underlying operations propagate when the run deadline has not expired.
    """
    async def run(
        self, publisher: PublisherService, execution_id: UUID, message: str, session_summary: str | None = None, artifact_context: str | None = None,
        *, tool_registry: ToolRegistry,
    ) -> AgentResponse:

        # Create fresh state and retain the original request for each model invocation.
        state = AgentState(
            execution=ExecutionState(execution_id=execution_id),
            research=ResearchState(
                request_message=message,
                session_summary=session_summary,
                artifact_context=artifact_context,
            )
        )

        timeout = asyncio.timeout(self.agent_config.timeout_seconds)
        start_time = perf_counter()

        try:
            async with timeout:
                response = await self._execute_loop(state, publisher, tool_registry)

        except TimeoutError as exc:

            if not timeout.expired():
                raise

            state.execution.status = AgentStatus.FAILED
            state.execution.termination_reason = AgentTerminationReason.TIMEOUT

            self.logger.warning(
                "Agent execution timed out at iteration %d",
                state.execution.iteration,
            )

            raise AgentTimeoutError(
                "Agent execution timed out."
            ) from exc

        except AgentTokenLimitError:
            state.execution.status = AgentStatus.FAILED
            state.execution.termination_reason = AgentTerminationReason.TOKEN_LIMIT
            raise

        except AgentIterationLimitError:
            state.execution.status = AgentStatus.FAILED
            state.execution.termination_reason = AgentTerminationReason.ITERATION_LIMIT
            raise

        except AgentExecutionError:
            state.execution.status = AgentStatus.FAILED
            state.execution.termination_reason = AgentTerminationReason.LLM_FAILURE
            raise

        finally:
            state.execution.finalize_timing(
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
        state.execution.status,
        state.execution.termination_reason,
        state.execution.iteration,
        state.execution.tool_execution_count.total_tools,
        state.execution.total_time,
        state.execution.execution_times.llm_execution_time,
        state.execution.execution_times.tools_execution_time,
        state.execution.execution_times.overhead_execution_time,
    )

        return AgentMappers.build_agent_response(response=response, state=state.execution, research_summary=state.research.summary or None)


    """
    Send the user message and available tool definitions to the model.
    Preserve response items and append tool results for subsequent requests.
    Accumulate usage and execute each admitted tool batch within the configured limits.
    Add discovered MCP tools to the run's registry for subsequent model requests.
    Return on natural completion, or use the reserved synthesis call when
    a tool-call, token, or iteration limit ends tool-enabled execution.
    Raise if a model response fails or the remaining budget blocks synthesis.
    """
    async def _execute_loop(self, state: AgentState, publisher: PublisherService, tool_registry: ToolRegistry) -> LLMResponse:

        # Reserve one model invocation for final synthesis.
        execution_limit = self.agent_config.max_iterations - 1

        # Start with the tool definitions available in this run's registry.
        tools = tool_registry.get_definitions()
        
        # Initialize the tool repetition flag
        repetition_detected = False
        new_tools_added = False
        response: LLMResponse | None = None

        # Use the same run registry to list tools and execute each batch.
        tool_batch_executor = ToolBatchExecutor(ToolExecutor(tool_registry, self.token_estimator,))

        for iteration in range(1, execution_limit + 1):

            # Check the run's remaining token budget before preparing a model request.
            self.execution_policy.validate_remaining_token_budget(state.execution)

            # Refresh tool definitions for the next model request after MCP discovery.
            if new_tools_added:
                tools = tool_registry.get_definitions()

            # Build the context before estimating the invocation budget.
            context = self._build_research_context(state, repetition_detected, iteration == execution_limit)

            # Check the budget and output tokens before compression
            remaining_budget = self.execution_policy.get_remaining_execution_budget(state.execution)
            available_output_tokens = self._calculate_invocation_budget(context, tools, remaining_budget)

            # Try preventive compression before sending the research request.
            await self._maybe_compress_context(state, repetition_detected, iteration == execution_limit, tools, remaining_budget, available_output_tokens, publisher)

            # Rebuild the context after potential compression.
            context = self._build_research_context(state, repetition_detected,iteration == execution_limit)

            # Reset flags for the upcoming iteration.
            artifact_generated = False
            new_tools_added = False
            repetition_detected = False

            # Compression itself consumes execution tokens.
            remaining_budget = self.execution_policy.get_remaining_execution_budget(state.execution)

            # Estimate the output budget after reserving tokens for synthesis.
            available_output_tokens = self._calculate_invocation_budget(context, tools, remaining_budget)

            # Use synthesis when the tool-enabled invocation cannot meet the output minimum.
            if available_output_tokens < self.agent_config.min_output_tokens:

                # Preserve a generated report when the run has too little budget for another call.
                if state.research.generated_document_ids and response is not None:

                    state.execution.status = AgentStatus.COMPLETED
                    state.execution.termination_reason = AgentTerminationReason.ARTIFACT_COMPLETION

                    return response

                self.logger.warning("Insufficient execution token budget | remaining=%d | available_output=%d", remaining_budget,available_output_tokens)

                return await self._synthesize(state, AgentTerminationReason.TOKEN_LIMIT, publisher, tool_batch_executor)

            state.execution.iteration = iteration

            # Publish the checks for starting a iteration where passed and the iteration started
            await publisher.publish_iteration_started(state.execution)

            self.logger.info("Starting Iteration number %d", state.execution.iteration)

            # Build the request
            request = LLMRequest(
                config=self.model_config,
                input=context,
                tools=tools,
                max_output_tokens=available_output_tokens,
            )

            # Use the same operation ID and sequence for the model call's start and outcome.
            operation_context = state.execution.create_operation_context()

            started_at = datetime.now(UTC)
            start_time = perf_counter()

            # Publish the llm started 
            await publisher.publish_llm_started(operation_context)

            try:
                response = await self.llm_client.generate(request)

            except (LLMConnectionError, LLMRateLimitError,LLMProviderError) as exc:
                # Publish a public error code before propagating the provider failure.
                await publisher.publish_llm_error(operation_context, started_at, perf_counter() - start_time, self._get_llm_error_code(exc))
                raise

            # Publish the outcome before using the response to advance the run.
            await publisher.publish_llm_outcome(operation_context, started_at, response)

            state.execution.execution_times.llm_execution_time += response.execution_time

            # Add reported usage to the run totals.
            if response.usage is not None:
                state.execution.accumulate_usage(response.usage)

            self.execution_policy.validate_token_budget(state.execution)

            # Synthesize from the existing context if the model hits its output token limit.
            if response.status != "completed":
                if (response.status == "incomplete" and response.incomplete_reason == "max_output_tokens"):
                    self.logger.warning( "LLM response reached its output token limit | iteration=%d",state.execution.iteration,)
                    return await self._synthesize(state, AgentTerminationReason.TOKEN_LIMIT, publisher, tool_batch_executor)

                self.logger.error("LLM response incomplete or failed | status=%s | reason=%s", response.status, response.incomplete_reason,)
                raise AgentExecutionError(f"LLM response status: {response.status}")

            # Check natural completion inside the iterations
            if not response.tool_calls:

                self.logger.info("Agent completed after %d iterations", state.execution.iteration)

                state.execution.status = AgentStatus.COMPLETED
                state.execution.termination_reason = AgentTerminationReason.NATURAL_COMPLETION

                return response

            # Switch to synthesis when the run reaches the reserved token threshold.
            if self.execution_policy.has_reached_synthesis_threshold(state.execution):
                return await self._synthesize(state, AgentTerminationReason.TOKEN_LIMIT, publisher,tool_batch_executor)

            # Switch to synthesis when the global tool budget is exhausted.
            if self.execution_policy.get_remaining_tool_calls(state.execution) == 0:
                return await self._synthesize(state, AgentTerminationReason.TOOL_CALL_LIMIT, publisher, tool_batch_executor)

            # Admit calls within the iteration budget and record the ones blocked by repetition.
            batch = self._prepare_tool_batch(state.execution, response.tool_calls)

            # Record model output before appending the matching tool results.
            iteration_items = cast(
                ResponseInputParam,
                [
                    item.model_dump(mode="json", exclude_unset=True)
                    for item in response.output_items
                ],
            )

            # Start timing when the batch has calls to execute.
            batch_start = perf_counter() if batch.allowed_calls else None

            try:
                # Create a operation context for every tool so we publish the event after
                operation_contexts = {
                    tool_call.call_id: state.execution.create_operation_context()
                    for tool_call in batch.allowed_calls
                }

                # Execute the batch and get the results
                executed_results = await tool_batch_executor.execute_batch(
                    batch.allowed_calls, self.agent_config.max_concurrent_tool_calls, operation_contexts,  publisher, self.agent_config.max_tool_output_tokens
                )

            finally:
                # Measure batch wall time only when at least one call was admitted.
                if batch_start is not None:
                    state.execution.execution_times.tools_execution_time += (
                        perf_counter() - batch_start
                    )

            # Allocate the batch output budget before adding tool results to the model context.
            context_results = self._apply_tool_batch_budget(executed_results)

            # Register tools into the tool count
            for tool_call in batch.allowed_calls:
                state.execution.register_tool_call(ToolUtils.get_tool_fingerprint(tool_call))

            state.execution.tool_calls_count += len(executed_results)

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

                    # Register discovered external MCP tools for this run.
                    self._register_external_tools(result, tool_registry)
                    new_tools_added = True

                else:
                    status = ToolExecutionStatus.FAILED

                metric = ToolMappers.map_tool_metrics(result=result, iteration=state.execution.iteration,status=status)

                state.execution.register_tool_execution(metric)

                # Keep the execution result for metrics and evidence.
                context_result = context_results.get(tool_call.call_id, result)
                # Keep each tool result with the output items from this iteration.
                iteration_items.append(ToolMappers.map_tool_result(context_result))

                state.research.evidence.extend(ToolMappers.map_research_evidence(result))

                # Keep the latest generated report for evaluation.
                document = ToolMappers.map_generated_document(tool_call, result)

                # Check if a document was generated
                if document is not None:

                    document_id, content = document

                    state.research.generated_document_ids.append(document_id)
                    state.research.latest_artifact_content = content

                    artifact_generated = True

            repetition_detected = batch.repetition_detected

            # Store the completed iteration before checking the active context size.
            state.research.register_iteration(iteration_items, self.agent_config.recent_iterations_to_preserve)

            # Trigger the evaluator if we got a document
            if artifact_generated:

                evaluation_result = await self._trigger_evaluation(state, publisher)

                if evaluation_result is not None:

                    # Return if we pass the evaluator
                    if (evaluation_result.passed and evaluation_result.score >= self.evaluation_config.acceptance_threshold):

                        state.execution.status = AgentStatus.COMPLETED
                        state.execution.termination_reason = AgentTerminationReason.EVALUATION_PASSED

                        return response

                    state.research.evaluation_feedback = evaluation_result

            # Finalize with the recorded tool results once research can no longer run tools.
            if self.execution_policy.get_remaining_tool_calls(state.execution) == 0:
                return await self._synthesize(
                    state, AgentTerminationReason.TOOL_CALL_LIMIT, publisher, tool_batch_executor,
                )

        self.logger.warning("Agent reached its iteration limit of %d", execution_limit)

        return await self._synthesize(state, AgentTerminationReason.ITERATION_LIMIT, publisher, tool_batch_executor)


    """
    Use the reserved model call to synthesize the gathered information without tools.
    Try one recovery compression if the current context leaves too little room for output.
    Record why research ended and parse the structured synthesis. Save a requested
    report through the document tool if the run has not already generated one.
    """
    async def _synthesize(self, state: AgentState, reason: AgentTerminationReason, publisher: PublisherService, tool_batch_executor: ToolBatchExecutor) -> LLMResponse:

        # Validate that synthesis is still possible.
        self.execution_policy.validate_remaining_token_budget(state.execution)

        if state.execution.iteration >= self.agent_config.max_iterations:
            raise AgentIterationLimitError("No remaining iteration for synthesis.")

        # Prepare the synthesis context.
        context = state.research.build_context()

        context.append({
            "role": "developer",
            "content": (
                self.SYNTHESIS_PROMPT
                + f"\nTermination reason: {reason.value}"
            ),
        })

        # Check the tokens that the schema consumes
        schema_tokens = self.token_estimator.count_tokens(SynthesisResult.model_json_schema())

        # Give synthesis access to the full remaining token budget.
        remaining_budget = self.execution_policy.get_remaining_synthesis_budget(state.execution)

        # Estimate the output budget for the synthesis context.
        available_output_tokens = self._calculate_invocation_budget(context, [], remaining_budget, extra_input_tokens=schema_tokens)

        # Try recovery compression only when synthesis cannot fit its minimum output.
        if available_output_tokens < self.agent_config.min_output_tokens:

            # Recovery uses the synthesis budget and can run below the preventive threshold.
            if (state.research.unsummarized_items and state.execution.context_compressions < self.agent_config.max_context_compressions):

                next_context = state.research.build_context(after_compression=True)

                next_context.append({
                    "role": "developer",
                    "content": (
                        self.SYNTHESIS_PROMPT
                        + f"\nTermination reason: {reason.value}"
                    ),
                })

                await self._trigger_summarization(
                    state, next_context, [], remaining_budget, publisher,
                    extra_follow_up_tokens=schema_tokens,
                )

                # Rebuild the actual context after compression.
                context = state.research.build_context()

                context.append({
                    "role": "developer",
                    "content": (
                        self.SYNTHESIS_PROMPT
                        + f"\nTermination reason: {reason.value}"
                    ),
                })

                # Recalculate the budget after summarization consumption.
                remaining_budget = self.execution_policy.get_remaining_synthesis_budget(
                    state.execution
                )

                available_output_tokens = self._calculate_invocation_budget(context, [], remaining_budget, extra_input_tokens=schema_tokens)

            if available_output_tokens < self.agent_config.min_output_tokens:

                raise AgentTokenLimitError(
                    "Insufficient remaining token budget for synthesis."
                )

        # Count synthesis only after it passes the budget check.
        state.execution.status = AgentStatus.SYNTHESIS
        state.execution.termination_reason = reason
        state.execution.iteration += 1

        await publisher.publish_iteration_started(state.execution)

        self.logger.info("Starting synthesis | iteration=%d | reason=%s", state.execution.iteration, reason)

        # Request a structured deliverable with no further tool calls.
        request = LLMRequest(
            config=self.model_config,
            input=context,
            tools=[],
            specific_response_format={
                    "type": "json_schema",
                    "name": "synthesis_result",
                    "schema": SynthesisResult.model_json_schema(),
                    "strict": True,
                },
            max_output_tokens=available_output_tokens,
        )

        # Correlate synthesis start and outcome using one operation context.
        operation_context = state.execution.create_operation_context()

        started_at = datetime.now(UTC)
        start_time = perf_counter()

        await publisher.publish_llm_started(operation_context, step_type=ExecutionStepType.SYNTHESIS,)

        try:
            response = await self.llm_client.generate(request)

        except (LLMConnectionError, LLMRateLimitError, LLMProviderError) as exc:
            await publisher.publish_llm_error(operation_context, started_at, perf_counter() - start_time, self._get_llm_error_code(exc), step_type=ExecutionStepType.SYNTHESIS)
            raise

        except asyncio.CancelledError:
            await publisher.publish_llm_error(operation_context, started_at, perf_counter() - start_time, error_code="cancelled", step_type=ExecutionStepType.SYNTHESIS)
            raise

        # Account for the synthesis invocation.
        state.execution.execution_times.llm_execution_time += response.execution_time

        if response.usage is not None:
            state.execution.accumulate_usage(response.usage)

        synthesis_result: SynthesisResult | None = None

        # Parse only completed responses without unexpected tool calls.
        if response.status == "completed" and not response.tool_calls:
            try:
                synthesis_result = SynthesisResult.model_validate_json(response.output_text)
            except ValidationError:
                self.logger.warning("Invalid structured synthesis response.")

        # Close the LLM operation before starting artifact generation.
        await publisher.publish_llm_outcome(operation_context, started_at, response, step_type=ExecutionStepType.SYNTHESIS, valid_response=synthesis_result is not None,)

        self.execution_policy.validate_token_budget(state.execution)

        if synthesis_result is None:
            raise AgentExecutionError("Invalid synthesis response.")

        final_content = synthesis_result.content

        # Persist the synthesized document if one has not already been generated.
        if (synthesis_result.deliverable_type == "document" and not state.research.generated_document_ids):
            artifact_generated = await self._generate_synthesis_artifact(state, synthesis_result, tool_batch_executor, publisher)

            if artifact_generated:
                final_content = (synthesis_result.summary or "The research report has been generated successfully.")

            else:
                final_content += (
                    "\n\nThe report could not be saved as a document. "
                    "Its content is provided above."
                )

        state.execution.status = AgentStatus.PARTIAL

        # Expose the Markdown content instead of the structured JSON response.
        return response.model_copy(
            update={"output_text": final_content}
        )

    """
    Admit calls in request order and block repetitions before changing run counters.
    """
    def _prepare_tool_batch(self, state: ExecutionState, tool_calls: list[ToolCall]) -> ToolBatch:

        batch = ToolBatch()
        admitted_counts: Counter[str] = Counter()

        # Check how many calls this iteration can admit.
        available_calls = self.execution_policy.get_available_iteration_tool_calls(state)

        for tool_call in tool_calls:
            fingerprint = ToolUtils.get_tool_fingerprint(tool_call)

            if self.execution_policy.exceeds_repetition_limit(state, fingerprint, admitted_counts[fingerprint]):

                batch.repetition_detected = True
                batch.rejected_results[tool_call.call_id] =  ToolUtils.build_repetition_result(tool_call)

            elif len(batch.allowed_calls) >= available_calls:
                batch.rejected_results[tool_call.call_id] =  ToolUtils.build_rejected_result(tool_call)

            else:
                batch.allowed_calls.append(tool_call)
                admitted_counts[fingerprint] += 1

        return batch

    """
    Build research context with any temporary instructions for the upcoming turn.
    Keep those instructions out of the stored research history.
    """
    def _build_research_context(
        self,
        state: AgentState,
        repetition_detected: bool,
        last_execution_iteration: bool,
        *,
        after_compression: bool = False,
    ) -> ResponseInputParam:

        context = state.research.build_context(after_compression=after_compression)

        # Warn the model about repetitions from the previous batch.
        if repetition_detected:
            context.append({
                "role": "developer",
                "content": self.REPETITION_WARNING_PROMPT,
            })

        # Add the pre-synthesis instruction on the last tool-enabled turn.
        if last_execution_iteration:
            context.append({
                "role": "developer",
                "content": self.PRE_SYNTHESIS_PROMPT,
            })

        # Add the state execution to the agent with the objective to give it context and limits
        context.append({
            "role": "developer",
            "content": self._build_execution_state_context(state.execution)
        })

        return context

    """
    Estimate the input consumption and calculate the maximum
    affordable output tokens for the next invocation using its system prompt.
    Include any additional input tokens supplied by the caller.
    """
    def _calculate_invocation_budget(
        self,
        input_items: ResponseInputParam,
        tools: list[FunctionToolParam],
        remaining_budget: int,
        specific_system_prompt: str | None = None,
        extra_input_tokens: int = 0,
    ) -> int:

        estimated_input_tokens = (
            self.token_estimator.estimate_request_tokens(
                specific_system_prompt
                if specific_system_prompt is not None
                else self.model_config.system_prompt,
                input_items,
                tools,
            )
        )

        estimated_input_tokens += extra_input_tokens

        return self.execution_policy.calculate_available_output_tokens(
                remaining_budget=remaining_budget,
                estimated_input_tokens=estimated_input_tokens,
                context_window=self.capabilities.context_window,
                max_output_tokens=self.model_config.max_output_tokens,
            )

    """
    Reserve capacity for the next research or synthesis invocation before requesting a summary.
    Return whether a completed summary reduced the active context and replaced older items.
    """
    async def _trigger_summarization(
        self,
        state: AgentState,
        next_context: ResponseInputParam,
        tools: list[FunctionToolParam],
        remaining_budget: int,
        publisher: PublisherService,
        *,
        extra_follow_up_tokens: int = 0,
    ) -> bool:

        # The placeholder includes the summary prefix. Reserve space for its generated text.
        next_input_tokens = (
            self.token_estimator.estimate_request_tokens(self.model_config.system_prompt, next_context, tools)
            + self.agent_config.execution_summary_max_output_tokens
            + extra_follow_up_tokens
        )

        min_output_tokens = self.agent_config.min_output_tokens

        next_available_output_tokens = self.execution_policy.calculate_available_output_tokens(
            remaining_budget=remaining_budget,
            estimated_input_tokens=next_input_tokens,
            context_window=self.capabilities.context_window,
            max_output_tokens=self.model_config.max_output_tokens,
        )

        if next_available_output_tokens < min_output_tokens:

            self.logger.warning("Insufficient capacity for follow-up after compression | available_output=%d", next_available_output_tokens)
            return False

        # Reserve the follow-up invocation before budgeting the compression call.
        next_invocation_cost =  next_input_tokens + self.agent_config.input_safety_margin + min_output_tokens

        compression_budget = remaining_budget - next_invocation_cost

        context_to_summarize = self.summary_service.build_context(state.research)

        available_output_tokens = self._calculate_invocation_budget(context_to_summarize, [], compression_budget, self.summary_service.SUMMARY_PROMPT)

        available_output_tokens = min(
            available_output_tokens,
            self.agent_config.execution_summary_max_output_tokens,
        )

        # Skip compression when the invocation cannot meet the output minimum.
        if available_output_tokens < min_output_tokens:

            self.logger.warning("Insufficient compression budget after reserving follow-up | available_output=%d", available_output_tokens)
            return False

        state.execution.context_compressions += 1

        try:

            # Use one operation context for the compression attempt.
            operation_context = state.execution.create_operation_context()

            started_at = datetime.now(UTC)
            start_time = perf_counter()

            await publisher.publish_llm_started(operation_context, step_type=ExecutionStepType.CONTEXT_COMPRESSION)

            response = await self.summary_service.summarize(context_to_summarize, available_output_tokens)

        except (
            LLMConnectionError,
            LLMRateLimitError,
            LLMProviderError,
        ) as exc:

            await publisher.publish_llm_error(operation_context, started_at, perf_counter() - start_time, self._get_llm_error_code(exc), step_type=ExecutionStepType.CONTEXT_COMPRESSION)
            self.logger.warning("Context compression failed | error=%s | ""Preserving original research context.", type(exc).__name__)
            return False

        state.execution.execution_times.llm_execution_time += (response.execution_time)

        if response.usage is not None:
            state.execution.accumulate_usage(response.usage)

        self.execution_policy.validate_token_budget(state.execution)

        summary = response.output_text

        if response.status != "completed" or not summary.strip() or response.tool_calls:

            # Report the rejected response while preserving the original context.
            await publisher.publish_llm_outcome(operation_context, started_at, response, step_type=ExecutionStepType.CONTEXT_COMPRESSION, valid_response=False)
            self.logger.warning("Context compression failed. Preserving original context.")
            return False

        # Include the summary message and its prefix when comparing active context sizes.
        previous_context_tokens = self.token_estimator.estimate_input_items_tokens(state.research.build_context())

        # Estimate how much tokens does the new compressed context has
        compressed_context_tokens = self.token_estimator.estimate_input_items_tokens(
            state.research.build_context(after_compression=True, replacement_summary=summary)
        )

        # Check if we reduced the size correctly
        if compressed_context_tokens >= previous_context_tokens:

            await publisher.publish_llm_error(operation_context, started_at, response.execution_time, error_code="compression_not_applied", step_type=ExecutionStepType.CONTEXT_COMPRESSION, token_usage=response.usage,)
            self.logger.warning("Context compression did not reduce context size.")
            return False

        state.research.update_summary(summary)

        # Report how many tokens the accepted summary removed from the active context.
        await publisher.publish_context_compressed(
            operation_context,
            started_at,
            response,
            reduced_context_tokens=(
                previous_context_tokens - compressed_context_tokens
            ),
        )

        self.logger.info("Context compressed | previous_tokens=%d | compressed_tokens=%d | reduced_context_tokens=%d", previous_context_tokens, compressed_context_tokens, previous_context_tokens - compressed_context_tokens)
        return True


    """
    Evaluate the latest generated report and record its outcome, timing, and token usage.
    """
    async def _trigger_evaluation(self, state: AgentState, publisher: PublisherService) -> EvaluationResult | None:

        # Get the last artifact generated for the session
        artifact_content = state.research.latest_artifact_content
        
        if artifact_content is None or (state.execution.evaluation_count >= self.evaluation_config.max_evaluations):
            return None

        remaining_budget = self.execution_policy.get_remaining_execution_budget(state.execution)

        if remaining_budget <= 0:
            self.logger.warning("Skipping evaluation due to insufficient execution budget." )
            return None

        # Use one operation ID for the evaluation start and outcome.
        operation_context = state.execution.create_operation_context()

        started_at = datetime.now(UTC)
        start_time = perf_counter()

        state.execution.evaluation_count += 1

        await publisher.publish_llm_started(operation_context, step_type=ExecutionStepType.EVALUATION)

        # Build the context from the current run's report and evidence.
        evaluation_context = EvaluationContext(
            request_message=state.research.request_message,
            session_summary=state.research.session_summary,
            research_summary=state.research.summary,
            artifact_content=artifact_content,
            evidence=state.research.evidence,
        )

        try:
            # Evalaute the document based on the context given
            outcome = await self.evaluation_service.evaluate_research_result(evaluation_context, remaining_budget)

            if outcome is None:
                # Close the started step when the evaluation cannot fit within its input budget.
                await publisher.publish_llm_error(
                    operation_context, started_at, 0.0, "incomplete",
                    step_type=ExecutionStepType.EVALUATION,
                )
                return None

            evaluation_result, evaluation_response = outcome

            state.execution.execution_times.llm_execution_time += (evaluation_response.execution_time)

            # Record usage even when the evaluator returns an invalid response.
            if evaluation_response.usage is not None:
                state.execution.accumulate_usage(evaluation_response.usage)

            self.execution_policy.validate_token_budget(state.execution)

            if evaluation_result is None:
                error_code: Literal["incomplete", "invalid_response"] = (
                    "incomplete" if evaluation_response.status == "incomplete" else "invalid_response"
                )
                await publisher.publish_llm_error(
                    operation_context, started_at, evaluation_response.execution_time, error_code,
                    step_type=ExecutionStepType.EVALUATION, token_usage=evaluation_response.usage,
                )
                return None

            state.execution.evaluation_executions.append(evaluation_result)

            await publisher.publish_evaluation_completed(operation_context, started_at, evaluation_response, evaluation_result)

            return evaluation_result

        except (LLMConnectionError, LLMRateLimitError, LLMProviderError) as exc:
            await publisher.publish_llm_error(operation_context, started_at, perf_counter() - start_time, self._get_llm_error_code(exc), step_type=ExecutionStepType.EVALUATION)

            return None

    """
    Register tools in this run's registry when a successful MCP discovery
    result includes the server name and remote tool definitions.
    """
    def _register_external_tools(self, result: ToolResult, tool_registry: ToolRegistry) -> None:

        if (result.success and result.name == MCPDiscoveryTool.name and isinstance(result.metadata, MCPDiscoveryMetadata)):

            tool_registry.register_external_tools(result.metadata, self.mcp_client)

    """
    Build temporary execution instructions to help the model plan
    its research within the remaining iteration and tool budgets.
    """
    def _build_execution_state_context(self, execution: ExecutionState,) -> str:

        # Reserve the final iteration for synthesis.
        execution_limit = self.agent_config.max_iterations - 1

        # The execution state has not yet been updated for the upcoming iteration.
        current_iteration = execution.iteration + 1

        remaining_iterations = max(0, execution_limit - current_iteration)

        remaining_tool_calls = self.execution_policy.get_remaining_tool_calls(
            execution
        )

        available_tool_calls = self.execution_policy.get_available_iteration_tool_calls(
            execution
        )

        return (
            "Current execution constraints:\n\n"
            f"- Research iteration: {current_iteration} of {execution_limit}.\n"
            f"- Remaining research iterations after this turn: {remaining_iterations}.\n"
            f"- Remaining tool calls: {remaining_tool_calls}.\n"
            f"- Maximum tool calls permitted in this iteration: {available_tool_calls}.\n"
            "- Final synthesis is reserved separately.\n\n"
            "Plan your next actions according to these constraints. "
            "Prioritize relevant, high-value tool calls and avoid redundant operations. "
            "Preserve sufficient resources to complete the requested research deliverable.\n\n"
            "Before completing the research, determine the most appropriate "
            "deliverable based on the original user request.\n"
            "If the user requested a report or the objective is best fulfilled "
            "by a standalone document, use the document_generation tool "
            "to persist the completed findings before returning a final response.\n"
            "If a direct conversational answer is more appropriate, "
            "return it without generating an artifact.\n"
            "Do not generate duplicate documents unless a revision is necessary.\n"
            "When a document has been successfully generated, "
            "provide a concise summary of its findings in your final response. "
            "Do not reproduce the complete document in the conversation. "
            "If document generation fails, provide the available findings directly.\n"
        )

    """
    Apply the adaptive batch output budget while preserving the original tool results for internal processing.
    """
    def _apply_tool_batch_budget(self, results: list[ToolResult]) -> dict[str, ToolResult]:

        # Allocate from the token counts after the per-tool limit has been applied.
        output_sizes = {
            result.call_id: result.output_tokens
            for result in results
            if result.success
        }

        # Get the token allocations for each result
        allocations = self.execution_policy.allocate_tool_output_budget(output_sizes)

        allocated_results: dict[str, ToolResult] = {}

        for result in results:

            # Failed tools do not contribute successful output content.
            if not result.success or result.output is None:
                allocated_results[result.call_id] = result
                continue

            allocated_tokens = allocations[result.call_id]

            # Preserve results that already fit within their allocation.
            if result.output_tokens <= allocated_tokens:
                allocated_results[result.call_id] = result
                continue

            try:
                # Shrink the output to the call's share of the batch budget.
                truncated_output = ToolUtils.truncate_tool_output(result.output, allocated_tokens, self.token_estimator)

            except ToolExecutionError:
                # Preserve the successful execution outcome when its
                # structured output cannot safely fit in the context.
                truncated_output = ""

            # Create a bounded representation without modifying the
            # original execution result.
            allocated_results[result.call_id] = result.model_copy(
                update={
                    "output": truncated_output,
                    "output_tokens": self.token_estimator.count_tokens(
                        truncated_output
                    ),
                    "truncated": True,
                }
            )

        return allocated_results

    """
    Evaluate whether the upcoming invocation requires context
    compression. Preserve recent iterations unless they are
    oversized or the execution is under budget pressure.
    """
    async def _maybe_compress_context(
        self,
        state: AgentState,
        repetition_detected: bool,
        last_execution_iteration: bool,
        tools: list[FunctionToolParam],
        remaining_budget: int,
        available_output_tokens: int,
        publisher: PublisherService,
    ) -> None:

        research = state.research

        # Stop once the run has used all its compression attempts.
        if state.execution.context_compressions >= self.agent_config.max_context_compressions:
            return

        # Try recovery compression when the next call cannot afford the minimum output.
        budget_pressure = available_output_tokens < self.agent_config.min_output_tokens

        recent_items: ResponseInputParam = [
            item
            for iteration_items in research.recent_iterations
            for item in iteration_items
        ]

        # Count the recent iteration items tokens
        recent_tokens = self.token_estimator.estimate_input_items_tokens(recent_items)

        # Release protected context provisionally when it is oversized or there is
        # no older context to summarize under budget pressure.
        released_context = (
            recent_tokens >= self.agent_config.context_compression_threshold
            or (budget_pressure and not research.unsummarized_items)
        )
        saved_recent = research.recent_iterations.copy() if released_context else []
        saved_older_count = len(research.unsummarized_items)
        compressed = False
        try:
            if released_context and research.recent_iterations:
                # Leave newer iterations protected once the remaining recent context fits.
                research.release_oldest_iteration()
                while (
                    research.recent_iterations
                    and recent_tokens >= self.agent_config.context_compression_threshold
                ):
                    recent_tokens = self.token_estimator.estimate_input_items_tokens([
                        item
                        for iteration_items in research.recent_iterations
                        for item in iteration_items
                    ])
                    if recent_tokens < self.agent_config.context_compression_threshold:
                        break
                    research.release_oldest_iteration()

            unsummarized_tokens = self.token_estimator.estimate_input_items_tokens(
                research.unsummarized_items
            )
            if not self.execution_policy.should_summary_context(
                state.execution, unsummarized_tokens, budget_pressure,
            ):
                return

            # Estimate the upcoming invocation using the compressed context.
            next_context = self._build_research_context(state, repetition_detected, last_execution_iteration, after_compression=True)
            compressed = await self._trigger_summarization(state, next_context, tools, remaining_budget, publisher)
            
        finally:
            # Keep the protected window intact if no summary was applied.
            if released_context and not compressed:
                research.recent_iterations[:] = saved_recent
                del research.unsummarized_items[saved_older_count:]

    """
    Save the synthesized report through the tool executor and record the artifact
    and tool metrics without another model invocation.
    """
    async def _generate_synthesis_artifact(self, state: AgentState, synthesis_result: SynthesisResult, tool_batch_executor: ToolBatchExecutor, publisher: PublisherService) -> bool:

        try:
            # Construct the tool call programmatically.
            tool_call = ToolUtils.build_document_tool_call(title=synthesis_result.title or "Research report", content=synthesis_result.content)
        except ValidationError:
            self.logger.warning("Invalid synthesized document arguments.")
            return False

        # Correlate document-tool events with a separate operation context.
        operation_contexts = {
            tool_call.call_id: state.execution.create_operation_context()
        }

        start_time = perf_counter()

        try:
            results = await tool_batch_executor.execute_batch(
                [tool_call],
                self.agent_config.max_concurrent_tool_calls,
                operation_contexts,
                publisher,
                self.agent_config.max_tool_output_tokens,
            )

        finally:

            state.execution.execution_times.tools_execution_time += perf_counter() - start_time


        result = results[0]

        # Register the finalization tool in the execution metrics.
        state.execution.tool_calls_count += 1
        state.execution.register_tool_call(ToolUtils.get_tool_fingerprint(tool_call))

        status = (
            ToolExecutionStatus.COMPLETED
            if result.success
            else ToolExecutionStatus.FAILED
        )

        state.execution.register_tool_execution(ToolMappers.map_tool_metrics(result=result, iteration=state.execution.iteration,status=status)
        )

        document = ToolMappers.map_generated_document(tool_call, result)

        if document is None:
            return False

        document_id, content = document

        state.research.generated_document_ids.append(document_id)
        state.research.latest_artifact_content = content

        return True

    """
    Map provider exceptions to public event codes without exposing exception details.
    """
    @staticmethod
    def _get_llm_error_code(
        exc: Exception,
    ) -> Literal["connection", "rate_limit", "provider"]:

        if isinstance(exc, LLMConnectionError):
            return "connection"

        if isinstance(exc, LLMRateLimitError):
            return "rate_limit"

        return "provider"