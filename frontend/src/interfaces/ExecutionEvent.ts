import type { AgentTerminationReason } from './AgentExecution.js'
import type AgentResponse from './AgentResponse.js'
import type Artifact from './Artifact.js'
import type EvaluationResult from './EvaluationResult.js'
import type { ExecutionStepType } from './ExecutionStep.js'
import type TokenUsage from './TokenUsage.js'

interface BaseEvent {
    execution_id: string
    timestamp: string
}

interface Operation extends BaseEvent {
    iteration: number
    sequence: number
    step_id: string
}

interface FinishedOperation extends Operation {
    started_at: string
    execution_time: number
}

type ModelStepType = Exclude<ExecutionStepType, 'tool_execution'>

interface ToolOperation {
    tool_name: string
    tool_call_id: string
}

export type OperationEvent =
    | (Operation & { type: 'llm_started'; step_type: ModelStepType })
    | (FinishedOperation & {
        type: 'llm_completed'
        step_type: ModelStepType
        status: 'completed'
        token_usage: TokenUsage | null
    })
    | (FinishedOperation & {
        type: 'llm_error'
        step_type: ModelStepType
        status: 'failed'
        token_usage: TokenUsage | null
        error_code: 'connection' | 'rate_limit' | 'provider' | 'incomplete'
            | 'invalid_response' | 'compression_not_applied' | 'cancelled'
    })
    | (Operation & ToolOperation & { type: 'tool_started' })
    | (FinishedOperation & ToolOperation & {
        type: 'tool_completed'
        step_type: 'tool_execution'
        status: 'completed'
    })
    | (FinishedOperation & ToolOperation & {
        type: 'tool_error'
        step_type: 'tool_execution'
        status: 'failed'
        error_code: 'invalid_parameters' | 'execution_failed'
    })
    | (FinishedOperation & {
        type: 'context_compressed'
        step_type: 'context_compression'
        status: 'completed'
        token_usage: TokenUsage | null
        reduced_context_tokens: number
    })
    | (FinishedOperation & {
        type: 'evaluation'
        step_type: 'evaluation'
        status: 'completed'
        token_usage: TokenUsage | null
        evaluation_result: EvaluationResult
    })

type ExecutionEvent =
    | OperationEvent
    | (BaseEvent & { type: 'metadata'; session_id: string })
    | (BaseEvent & { type: 'iteration_started'; iteration: number })
    | (BaseEvent & { type: 'artifact_created'; iteration: number; operation_id: string; artifact: Artifact })
    | (BaseEvent & { type: 'done'; status: 'completed' | 'partial'; response: AgentResponse })
    | (BaseEvent & { type: 'error'; status: 'failed'; termination_reason: AgentTerminationReason | null; error: string })

export type { ExecutionEvent as default }
