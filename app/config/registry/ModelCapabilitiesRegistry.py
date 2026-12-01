from app.config.ModelCapabilities import ModelCapabilities
from app.config.ModelConfig import ModelConfig

"""
Registry of supported model limits used by the AI service.
Each entry maps a model name to its context window and maximum completion-token limit.
"""
MODEL_CAPABILITIES: dict[str, ModelCapabilities] = {
    "gpt-6-luna": ModelCapabilities(
        context_window=1_050_000,
        max_output_tokens=128_000,
        supports_tool_calling=True,
        supports_structured_output=True,
        supported_reasoning_efforts=(
            "none", "low", "medium", "high", "xhigh", "max"
        ),
    ),
    "gpt-6.1-terra": ModelCapabilities(
        context_window=1_050_000,
        max_output_tokens=128_000,
        supports_tool_calling=True,
        supports_structured_output=True,
        supported_reasoning_efforts=(
            "none", "low", "medium", "high", "xhigh", "max"
        ),
    ),
    "gpt-5.4-mini": ModelCapabilities(
        context_window=400_000,
        max_output_tokens=128_000,
        supports_tool_calling=True,
        supports_structured_output=True,
        supported_reasoning_efforts=(
            "none", "low", "medium", "high", "xhigh"
        ),
    ),
}

class ModelCapabilitiesRegistry:

    """
    Retrieves the context window and maximum completion-token limits for a registered model.

    model: Model name supplied by OpenAIConfig.
    Returns: Registered context-window and maximum-completion token counts.
    Raises: ValueError if the model name is blank or not in the registry.
    """
    def get_model_capabilities(self, model: str) -> ModelCapabilities:
        if not model or not model.strip():
            raise ValueError("The configured model name cannot be blank")

        if model not in MODEL_CAPABILITIES:
            raise ValueError(
                f"No capabilities registered for model '{model}'"
            )

        return MODEL_CAPABILITIES[model]

    '''
    Validates the model configuration against the registered capabilities.
    Raises: ValueError if the configuration exceeds the model's capabilities.
    '''
    def validate_model_config(self, config: ModelConfig) -> None:

        capabilities = self.get_model_capabilities(config.model)

        if config.max_output_tokens > capabilities.max_output_tokens:
            raise ValueError(
                "Configured output token limit exceeds model capabilities"
            )

        if config.reasoning_effort not in capabilities.supported_reasoning_efforts:
            raise ValueError(
                f"Reasoning effort '{config.reasoning_effort}' "
                f"is not supported by model '{config.model}'"
            )