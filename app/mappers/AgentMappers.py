from app.dto.agents.AgentResponse import AgentResponse
from app.dto.llms.LLMResponse import LLMResponse
from app.state.ExecutionState import ExecutionState

"""
Translate agent run state and model responses into the API response.
"""
class AgentMappers:

    """
    Combine the final model response with the run's usage, tool outcomes, and timing.
    """
    @staticmethod
    def build_agent_response(
        response: LLMResponse, state: ExecutionState, research_summary: str | None = None,
    ) -> AgentResponse:

        return AgentResponse(
            id=response.id,
            model=response.model,

            status=state.status,
            termination_reason=state.termination_reason,

            llm_status=response.status,

            content=response.output_text,
            usage=state.usage,
            iterations=state.iteration,
            context_compressions=state.context_compressions,
            tool_calls_count=state.tool_calls_count,
            research_summary=research_summary,

            tool_execution_count=state.tool_execution_count,

            incomplete_reason=response.incomplete_reason,

            total_execution_time=state.total_time,
            execution_times=state.execution_times,

            tool_executions=state.tool_executions,
        )