import type AgentExecution from './AgentExecution.js'
import type { ExecutionStatus } from './AgentExecution.js'
import type Artifact from './Artifact.js'
import type EvaluationResult from './EvaluationResult.js'
import type ExecutionStep from './ExecutionStep.js'
import type Session from './Session.js'

export type SessionListItem = Pick<Session, 'id' | 'title' | 'updated_at'>

export interface WorkspaceArtifact extends Artifact {
    executionId: string
    operationId?: string
}

export interface RunArtifact extends WorkspaceArtifact {
    reportIndex: number
}

export interface TimelineStep extends Pick<ExecutionStep, 'step_id' | 'iteration' | 'sequence' | 'started_at' | 'step_type'> {
    status: ExecutionStep['status'] | 'running'
    execution_time?: number
    token_usage?: ExecutionStep['token_usage']
    tool_name?: string
    tool_call_id?: string
    error_code?: string
    reduced_context_tokens?: number
    evaluation_result?: EvaluationResult
}

export interface EvaluationMetrics {
    duration: number | null
    tokens: number | null
}

export interface WorkspaceRun extends Partial<Omit<AgentExecution, 'id' | 'request_message' | 'status'>> {
    id: string | null
    request_message: string
    status: ExecutionStatus | 'disconnected'
    operations: Record<string, TimelineStep>
    observedIterations: number[]
}
