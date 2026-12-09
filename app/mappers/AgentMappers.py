from app.dto.agents.AgentResponse import AgentResponse
from app.models.agents.AgentState import AgentState
from app.models.llms.LLMResponse import LLMResponse

"""
Translate agent run state and model responses into the API response.
"""
class AgentMappers:

    """
    Combine the final model response with the usage and tool counters from the run.
    """
    @staticmethod
    def build_agent_response(response: LLMResponse, state: AgentState,) -> AgentResponse:

        return AgentResponse(
            id=response.id,
            model=response.model,
            status=state.status,
            termination_reason=state.termination_reason,
            llm_status=response.status,
            content=response.output_text,
            usage=state.usage,
            iterations=state.iteration,
            tool_calls_count=state.tool_calls_count,
            incomplete_reason=response.incomplete_reason,
        )