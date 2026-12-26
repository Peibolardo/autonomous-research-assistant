import type EvaluationResult from '../interfaces/EvaluationResult.js'
import type ExecutionEvent from '../interfaces/ExecutionEvent.js'
import type { OperationEvent } from '../interfaces/ExecutionEvent.js'
import type ExecutionStep from '../interfaces/ExecutionStep.js'
import type { TimelineStep } from '../interfaces/Workspace.js'

/**
 * Read POST-based SSE until the server emits a terminal event. Treat a closed
 * stream without a terminal event as an interrupted execution.
 */
export async function readExecutionStream(response: Response, onEvent: (event: ExecutionEvent) => void): Promise<void> {
    if (!response.body) {
        throw new Error('The server did not return a readable execution stream.')
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    try {
        while (true) {
            const { value, done } = await reader.read()
            buffer += decoder.decode(value, { stream: !done })

            // Network reads can split either an SSE frame or a UTF-8 code point.
            const frames = buffer.split(/\r?\n\r?\n/)
            buffer = frames.pop() ?? ''

            for (const frame of frames) {
                const lines = frame.split(/\r?\n/)
                const event = lines.find(line => line.startsWith('event:'))?.slice(6).trim()
                const data = lines.filter(line => line.startsWith('data:'))
                    .map(line => line.slice(5).replace(/^ /, '')).join('\n')

                if (!event || !data) continue

                const payload = JSON.parse(data) as ExecutionEvent
                onEvent(payload)

                if (event === 'done' || event === 'error') return
            }

            if (done) {
                throw new Error('The connection closed before the run reported an outcome.')
            }
        }
    } finally {
        await reader.cancel().catch(() => {})
        reader.releaseLock()
    }
}

/**
 * Map completed historical steps to the same fields used by live operations.
 */
export function toTimelineStep(step: ExecutionStep): TimelineStep {
    const { tool_name, tool_call_id } = step.input_data ?? {}
    const { error_code, reduced_context_tokens, evaluation_result } = step.output_data ?? {}

    return {
        ...step,
        tool_name: typeof tool_name === 'string' ? tool_name : undefined,
        tool_call_id: typeof tool_call_id === 'string' ? tool_call_id : undefined,
        error_code: typeof error_code === 'string' ? error_code : undefined,
        reduced_context_tokens: typeof reduced_context_tokens === 'number' ? reduced_context_tokens : undefined,
        evaluation_result: step.step_type === 'evaluation' ? readEvaluationResult(evaluation_result) : undefined,
    }
}

/**
 * Read the structured evaluation result stored with a completed step.
 */
function readEvaluationResult(value: unknown): EvaluationResult | undefined {
    if (!value || typeof value !== 'object') return undefined

    const { passed, score, feedback, missing_requirements, unsupported_claims } = value as Record<string, unknown>
    if (typeof passed !== 'boolean' || typeof score !== 'number' || typeof feedback !== 'string'
        || !Array.isArray(missing_requirements) || !missing_requirements.every(item => typeof item === 'string')
        || !Array.isArray(unsupported_claims) || !unsupported_claims.every(item => typeof item === 'string')) {
        return undefined
    }

    return { passed, score, feedback, missing_requirements, unsupported_claims }
}

/**
 * Merge a start and its eventual outcome using their shared step ID.
 */
export function recordOperation(operations: Record<string, TimelineStep>, payload: OperationEvent): void {
    const previous = operations[payload.step_id]

    operations[payload.step_id] = {
        ...previous,
        ...payload,
        step_type: 'step_type' in payload ? payload.step_type : previous?.step_type ?? 'tool_execution',
        status: 'status' in payload ? payload.status : 'running',
        started_at: 'started_at' in payload ? payload.started_at : payload.timestamp,
    }
}
