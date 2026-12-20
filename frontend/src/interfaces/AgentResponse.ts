import type { AgentTerminationReason } from './AgentExecution.js'
import type ExecutionMetrics from './ExecutionMetrics.js'
import type { ToolExecutionMetrics } from './ExecutionMetrics.js'
import type TokenUsage from './TokenUsage.js'

export default interface AgentResponse extends ExecutionMetrics {
    id: string
    model: string
    status: 'execution' | 'synthesis' | 'completed' | 'partial' | 'failed'
    termination_reason: AgentTerminationReason | null
    llm_status: string | null
    content: string
    usage: TokenUsage | null
    research_summary: string | null
    incomplete_reason: string | null
    total_execution_time: number
    tool_executions: ToolExecutionMetrics[]
}
