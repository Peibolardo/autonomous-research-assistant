import type ExecutionMetrics from './ExecutionMetrics.js'
import type TokenUsage from './TokenUsage.js'

export type ExecutionStatus = 'running' | 'completed' | 'partial' | 'failed'

export type AgentTerminationReason =
    | 'natural_completion'
    | 'iteration_limit'
    | 'tool_call_limit'
    | 'token_limit'
    | 'timeout'
    | 'cancelled'
    | 'repeated_tool_calls'
    | 'recovery_limit'
    | 'llm_failure'
    | 'artifact_completion'
    | 'evaluation_passed'

export default interface AgentExecution extends ExecutionMetrics {
    id: string
    session_id: string
    request_message: string
    final_response: string | null
    model: string
    status: ExecutionStatus
    termination_reason: AgentTerminationReason | null
    token_usage: TokenUsage | null
    research_summary: string | null
    created_at: string
    completed_at: string | null
}
