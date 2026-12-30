import json
import logging
from pathlib import Path

from openai.types.responses import ResponseInputParam

from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.dto.llms.LLMRequest import LLMRequest
from app.dto.llms.LLMResponse import LLMResponse
from app.infraestructure.TokenEstimator import TokenEstimator
from app.state.ResearchState import ResearchState


class SummaryService:

    SUMMARY_PROMPT = (
        Path(__file__).resolve().parent.parent
        / "prompts"
        / "summarize_prompt.txt"
    ).read_text(encoding="utf-8").strip()

    SESSION_SUMMARY_PROMPT = (
        Path(__file__).resolve().parent.parent
        / "prompts"
        / "session_summary_prompt.txt"
    ).read_text(encoding="utf-8").strip()

    """
    Keep the LLM client and the configuration used to build and budget summary requests.
    """
    def __init__(
        self,
        llm_client: LLMClient,
        model_config: ModelConfig,
        agent_config: AgentConfig,
    ) -> None:

        self.llm_client = llm_client
        self.model_config = model_config
        self.agent_config = agent_config

        self.logger = logging.getLogger(__name__)



    """
    Request an updated summary without tools using the dedicated summary prompt.
    Cap the response at the smaller of the remaining output budget and the summary limit.
    """
    async def summarize(self, context_to_summarize: ResponseInputParam, available_output_tokens: int) -> LLMResponse:

        # Compression does not require the reasoning effort used for research.
        request = LLMRequest(
        config=self.model_config.model_copy(
            update={"reasoning_effort": "none"}
        ),
        input=context_to_summarize,
        tools=[],
        specific_system_prompt=self.SUMMARY_PROMPT,
        max_output_tokens=min(
            available_output_tokens,
            self.agent_config.execution_summary_max_output_tokens,
            ),
        )

        return await self.llm_client.generate(request)


    """
    Summarize persisted session knowledge using its own input and output budget.
    Truncate oversized text fields together and keep artifact references when space permits.
    """
    async def summarize_session(
        self,
        text_fields: dict[str, str | None],
        artifacts: list[dict[str, str]],
        token_estimator: TokenEstimator,
    ) -> str | None:
        
        capabilities = ModelCapabilitiesRegistry().get_model_capabilities(self.model_config.model)

        output_tokens = min(
            self.agent_config.session_summary_max_output_tokens,
            self.model_config.max_output_tokens,
            capabilities.max_output_tokens,
        )

        input_budget = (
            capabilities.context_window - output_tokens - self.agent_config.input_safety_margin
        )

        if output_tokens <= 0 or input_budget <= 0:
            return None

        included_artifacts: list[dict[str, str]] = []

        """
        Encode the candidate context and check its total input estimate.
        """
        def build_input(fields: dict[str, str | None]) -> ResponseInputParam | None:
            payload = {**fields, "new_artifacts": included_artifacts}
            items: ResponseInputParam = [
                {
                    "role": "user",
                    "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                }
            ]
            if token_estimator.estimate_request_tokens(self.SESSION_SUMMARY_PROMPT, items, []) > (input_budget):
                return None
            
            return items

        fields = text_fields
        items = build_input(fields)

        if items is None:
            # Find a shared character cap so every supplied text field can contribute.
            low, high = 1, max((len(text or "") for text in fields.values()), default=0)
            while low <= high:
                size = (low + high) // 2
                candidate = {
                    key: text[:size] if text is not None else None
                    for key, text in text_fields.items()
                }
                bounded_items = build_input(candidate)
                if bounded_items is None:
                    high = size - 1
                else:
                    fields, items = candidate, bounded_items
                    low = size + 1

        if items is None:
            self.logger.warning("Session summary context exceeds the model input budget")
            return None

        for artifact in artifacts:
            included_artifacts.append(artifact)
            candidate_items = build_input(fields)
            if candidate_items is None:
                included_artifacts[-1] = {
                    key: value for key, value in artifact.items() if key != "content"
                }
                candidate_items = build_input(fields)
            if candidate_items is None:
                included_artifacts.pop()
            else:
                items = candidate_items

        response = await self.llm_client.generate(
            LLMRequest(
                config=self.model_config,
                input=items,
                tools=[],
                specific_system_prompt=self.SESSION_SUMMARY_PROMPT,
                max_output_tokens=output_tokens,
            )
        )
        if (
            response.status != "completed"
            or response.incomplete_reason is not None
            or response.tool_calls
            or any(item.type == "function_call" for item in response.output_items)
        ):
            return None

        return response.output_text.strip() or None

    """
    Build one JSON message with the original request, previous summary, and older research.
    Omit encrypted reasoning payloads from the message and preserve the original items.
    """
    def build_context(
        self,
        research: ResearchState
    ) -> ResponseInputParam:

        readable_items = [
            {
                key: value
                for key, value in item.items()
                if key != "encrypted_content"
            }
            if item.get("type") == "reasoning"
            else item
            for item in research.unsummarized_items
        ]

        research_data = {
            "original_request": research.request_message,
            "previous_summary": research.summary,
            "research_items": readable_items,
        }

        return [
            {
                "role": "user",
                "content": json.dumps(
                    research_data,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            }
        ]