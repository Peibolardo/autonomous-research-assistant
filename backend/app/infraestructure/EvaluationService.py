from pathlib import Path

from openai.types.responses import ResponseInputParam
from pydantic import ValidationError

from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.EvaluationConfig import EvaluationConfig
from app.config.ModelConfig import ModelConfig
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.dto.evaluation.EvaluationContext import EvaluationContext
from app.dto.evaluation.EvaluationResult import EvaluationResult
from app.dto.evaluation.ResearchEvidence import ResearchEvidence
from app.dto.llms.LLMRequest import LLMRequest
from app.dto.llms.LLMResponse import LLMResponse
from app.infraestructure.TokenEstimator import TokenEstimator

"""
Evaluate a generated report against the user request and available research evidence.
"""
class EvaluationService:

    EVALUATION_PROMPT = (
            Path(__file__).resolve().parent.parent
            / "prompts"
            / "evaluation_prompt.txt"
        ).read_text(encoding="utf-8").strip()

    """
    Keep the model settings, evaluation limits, and token estimator for evaluation calls.
    """
    def __init__(
        self,
        llm_client: LLMClient,
        evaluation_config: EvaluationConfig,
        model_config: ModelConfig,
        estimator: TokenEstimator,
        agent_config: AgentConfig,
    ) -> None:
        
        self.llm_client = llm_client
        self.model_config = model_config
        self.evaluation_config = evaluation_config
        self.estimator = estimator
        self.agent_config = agent_config

    """
    Evaluate the bounded report context and return the parsed result with provider metadata.
    Return None when the context cannot fit, or a response without a result if validation fails.
    """
    async def evaluate_research_result(self, evaluation_context: EvaluationContext, remaining_budget: int) -> tuple[EvaluationResult | None, LLMResponse] | None:

        capabilities = ModelCapabilitiesRegistry().get_model_capabilities(self.model_config.model)

        output_tokens = min(
                    self.evaluation_config.max_evaluation_token_budget,
                    self.model_config.max_output_tokens,
                    capabilities.max_output_tokens,
                )

        # Respect both the model context window and the remaining execution budget.
        input_budget = (min(capabilities.context_window, remaining_budget) - output_tokens - self.agent_config.input_safety_margin)

        if output_tokens <= 0 or input_budget <= 0:
            return None

        evaluation_input = self._build_evaluation_input(evaluation_context, input_budget)

        if evaluation_input is None:
            return None

        request = LLMRequest(
            config=self.model_config,
            input=evaluation_input,
            tools=[],
            max_output_tokens=output_tokens,
            specific_system_prompt=self.EVALUATION_PROMPT,
            specific_response_format={
                    "type": "json_schema",
                    "name": "evaluation_result",
                    "schema": EvaluationResult.model_json_schema(),
                    "strict": True,
                }
            )

        # Verify the final serialized input and structured response schema.
        estimated_input_tokens = self.estimator.estimate_request_tokens(self.EVALUATION_PROMPT, evaluation_input, [])

        estimated_input_tokens += self.estimator.count_tokens(EvaluationResult.model_json_schema())

        if estimated_input_tokens > input_budget:
            return None

        # Call the LLM to evaluate
        response = await self.llm_client.generate(request)

        if response.status != "completed" or response.tool_calls:
            return None, response

        try:
            evaluation_result = EvaluationResult.model_validate_json(response.output_text)
        except ValidationError:
            return None, response

        return evaluation_result, response
        

    """
    Fit the report and evidence within the model and evaluation limits.
    Include the execution and session summaries when there is budget left.
    """
    def _build_evaluation_input(
        self, evaluation_context: EvaluationContext, input_budget: int,
    ) -> ResponseInputParam | None:

        evidence_supported: list[ResearchEvidence] = []
        evidence_tokens_count = 0

        hard_limit = min(
            self.evaluation_config.max_allowed_input_tokens,
            input_budget,
        )

        remaining_tokens = min(
            self.evaluation_config.max_input_tokens,
            hard_limit,
        )

        # Keep evidence within its own token limit.
        for evidence in evaluation_context.evidence:

            evidence_tokens = self.estimator.count_tokens(evidence.model_dump_json())

            if evidence_tokens_count + evidence_tokens > self.evaluation_config.source_evidence_token_budget:
                continue

            if evidence_tokens > remaining_tokens:
                continue

            evidence_tokens_count += evidence_tokens

            evidence_supported.append(evidence)

        # Preserve the request and report before adding optional summaries.
        context = EvaluationContext(
            request_message=evaluation_context.request_message,
            artifact_content=evaluation_context.artifact_content,
            evidence=evidence_supported,
        )

        # Estimate the required payload including instructions and message overhead.
        compulsory_context_tokens = self.estimator.estimate_request_tokens(
            system_prompt=self.EVALUATION_PROMPT,
            input_items=self._serialize_evaluation_context(context),
            tools=[],
        )

        if compulsory_context_tokens > remaining_tokens:

            if compulsory_context_tokens > hard_limit:
                # TODO: Publish a failed evaluation event when the agent handles skips.
                return None

            remaining_tokens = hard_limit

        remaining_tokens -= compulsory_context_tokens

        # Check if we can add the research summary
        if evaluation_context.research_summary:
            execution_summary_tokens = self.estimator.count_tokens(evaluation_context.research_summary)

            if execution_summary_tokens <= remaining_tokens:

                # Add the research summary to the context
                context.research_summary = evaluation_context.research_summary
                remaining_tokens -= execution_summary_tokens

        # Check if we can add the session summary
        if evaluation_context.session_summary:
            session_summary_tokens = self.estimator.count_tokens(evaluation_context.session_summary)

            if session_summary_tokens <= remaining_tokens:
                context.session_summary = evaluation_context.session_summary
                
        return self._serialize_evaluation_context(context)


    """
    Serialize the evaluation context into the input format
    expected by the LLM.
    """
    def _serialize_evaluation_context(
        self,
        evaluation_context: EvaluationContext,
    ) -> ResponseInputParam:

        return [
            {
                "role": "user",
                "content": evaluation_context.model_dump_json(exclude_none=True)
            }
        ]

