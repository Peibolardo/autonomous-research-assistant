from app.client.LLMClient import LLMClient
from app.config.ModelConfig import ModelConfig
from app.models.llms.LLMResponse import LLMResponse
from app.state.ResearchState import ResearchState


class SummaryService:

    def __init__(self, llm_client: LLMClient, model_config: ModelConfig) -> None:

        self.llm_client = llm_client
        self.model_config = model_config

    async def summarize(
        self,
        research: ResearchState,
        max_output_tokens: int,
    ) -> LLMResponse:

        ...