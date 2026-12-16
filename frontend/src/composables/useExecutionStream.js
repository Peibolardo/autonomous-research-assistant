/**
 * Read POST-based SSE until the server emits a terminal event.
 */
export async function readExecutionStream(response, onEvent) {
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

                onEvent(event, JSON.parse(data))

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
export function toTimelineStep(step) {
    return {
        ...step,
        tool_name: step.input_data?.tool_name,
        tool_call_id: step.input_data?.tool_call_id,
        error_code: step.output_data?.error_code,
        reduced_context_tokens: step.output_data?.reduced_context_tokens,
    }
}

/**
 * Merge a start and its eventual outcome using their shared step ID.
 */
export function recordOperation(operations, event, payload) {
    const previous = operations[payload.step_id]
    const starting = event.endsWith('_started')

    operations[payload.step_id] = {
        ...previous,
        ...payload,
        step_type: payload.step_type ?? previous?.step_type ?? 'tool_execution',
        status: payload.status ?? 'running',
        started_at: starting ? payload.timestamp : payload.started_at,
    }
}
