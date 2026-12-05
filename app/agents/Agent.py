import logging

from app.client.LLMClient import LLMClient
from app.config.ModelConfig import ModelConfig
from app.config.registry.ModelCapabilitiesRegistry import ModelCapabilitiesRegistry
from app.models.LLMRequest import LLMRequest
from app.models.LLMResponse import LLMResponse


class Agent:
    
    def __init__(self, llm_client: LLMClient, config: ModelConfig) -> None:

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

    """
    Function that runs the agent with the given request.

    The agent uses the LLM client to generate a response based on the input
    and configuration in LLMRequest.
    The response is returned as an LLMResponse object.
    """
    async def run(self, message: str) -> LLMResponse:
        request = LLMRequest(
            config=self.config,
            input=[
                {
                    "role": "user",
                    "content": message,
                }
            ],
        )

        return await self.llm_client.generate(request)
