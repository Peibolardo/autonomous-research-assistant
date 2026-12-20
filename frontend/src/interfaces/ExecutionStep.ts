import type TokenUsage from './TokenUsage.js'

export type ExecutionStepType = 'llm_invocation' | 'tool_execution' | 'context_compression' | 'synthesis' | 'evaluation'
export type ExecutionStepStatus = 'completed' | 'failed'

type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue }

export default interface ExecutionStep {
    step_id: string
    iteration: number
    sequence: number
    step_type: ExecutionStepType
    status: ExecutionStepStatus
    input_data: Record<string, JsonValue> | null
    output_data: Record<string, JsonValue> | null
    token_usage: TokenUsage | null
    execution_time: number
    started_at: string
}
