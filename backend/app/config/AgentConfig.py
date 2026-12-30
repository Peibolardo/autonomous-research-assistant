from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

"""
Configure the execution limits for each agent run.

- max_iterations: Maximum number of research and synthesis calls for the run.
- max_tool_calls: Maximum number of model-requested tool calls admitted during research.
- max_tool_calls_per_iteration: Maximum calls admitted from one model response.
- max_identical_tool_calls: Maximum executions of the same tool with equivalent arguments.
- max_concurrent_tool_calls: Maximum number of tool executions that may overlap.
- max_tool_output_tokens: Token limit applied to each tool result.
- max_tool_batch_output_tokens: Combined token allowance for tool results sent back to the model.
- max_total_tokens: Total token budget for the run.
- timeout_seconds: Deadline for the run in seconds.
- synthesis_token_budget: Token reserve used to decide when to switch to final synthesis.
- min_output_tokens: Minimum output allocation required before invoking the model.
- input_safety_margin: Extra tokens reserved on top of each input estimate.
- execution_summary_max_output_tokens: Maximum output per execution research summary.
- context_compression_threshold: Token threshold for preventive compression and for releasing
  oversized recent context from protection.
- recent_iterations_to_preserve: Number of recent iteration batches protected from compression.
- max_context_compressions: Maximum compression attempts per run, including recovery.
- session_summary_max_output_tokens: Maximum output per background session memory update.
- artifact_context_token_budget: Maximum estimated tokens from recent session artifacts.
- max_recent_artifacts: Maximum recent artifacts considered when starting an execution.
"""
class AgentConfig(BaseSettings):

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Execution limits
    max_total_tokens: int = Field(default=150_000, validation_alias="MAX_AGENT_TOKENS", gt=0 )
    synthesis_token_budget: int = Field(default=25_000, validation_alias="SYNTHEZISE_TOKENS", gt=0)
    min_output_tokens: int = Field(default=1024, gt=0)
    input_safety_margin: int = Field(default=2000, ge=0)
    max_iterations: int = Field(default=10, validation_alias="MAX_AGENT_ITERATIONS", gt=0)

    # Tools config 
    max_tool_calls: int = Field(default=20, validation_alias="MAX_TOOL_CALLS", gt=0)
    max_identical_tool_calls: int = Field(default=3, ge=1)
    max_concurrent_tool_calls: int = Field(default=5, ge=1)
    max_tool_output_tokens: int = Field(default=4000, ge=1)
    max_tool_calls_per_iteration: int = Field(default=5, ge=1)
    max_tool_batch_output_tokens: int = Field(default=12000, ge=1)

    # Execution summary and compression limits
    execution_summary_max_output_tokens: int = 3000
    context_compression_threshold: int = 10000
    recent_iterations_to_preserve: int = Field(default=1, ge=0)
    recent_context_token_budget: int = Field(default=6000, ge=0)
    max_context_compressions: int = 3

    # Session summary and artifact context limits
    session_summary_max_output_tokens: int = 2000
    artifact_context_token_budget: int = 6000
    max_recent_artifacts: int = 2

    timeout_seconds: float = Field(default=120,validation_alias="AGENT_TIMEOUT", gt=0)
