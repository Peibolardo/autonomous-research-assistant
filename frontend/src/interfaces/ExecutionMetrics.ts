export interface TimeDistribution {
    llm_execution_time: number
    tools_execution_time: number
    overhead_execution_time: number
}

export interface ToolExecutionCount {
    successful_tools: number
    failed_tools: number
    rejected_tools: number
    cancelled_tools: number
    total_tools: number
}

export interface ToolExecutionMetrics {
    call_id: string
    name: string
    iteration: number
    success: boolean
    status: 'completed' | 'failed' | 'rejected' | 'cancelled'
    execution_time: number | null
}

export default interface ExecutionMetrics {
    iterations: number
    context_compressions: number
    tool_calls_count: number
    execution_times: TimeDistribution
    tool_execution_count: ToolExecutionCount
    total_execution_time: number | null
}
