import json
import logging
from pathlib import Path

from openai.types.responses import ResponseInputParam

from app.client.LLMClient import LLMClient
from app.config.AgentConfig import AgentConfig
from app.config.ModelConfig import ModelConfig
from app.models.llms.LLMRequest import LLMRequest
from app.models.llms.LLMResponse import LLMResponse
from app.state.ResearchState import ResearchState


class SummaryService:

    SUMMARY_PROMPT = (
        Path(__file__).resolve().parent.parent
        / "prompts"
        / "summarize_prompt.txt"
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
    async def summarize(
        self,
        context_to_summarize: ResponseInputParam,
        available_output_tokens: int,
    ) -> LLMResponse:

        request = LLMRequest(
        config=self.model_config,
        input=context_to_summarize,
        tools=[],
        specific_system_prompt=self.SUMMARY_PROMPT,
        max_output_tokens=min(
            available_output_tokens,
            self.agent_config.summary_max_output_tokens,
            ),
        )

        return await self.llm_client.generate(request)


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