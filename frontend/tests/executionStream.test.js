import assert from 'node:assert/strict'
import { test } from 'node:test'

import { readExecutionStream, recordOperation, toTimelineStep } from '../src/composables/useExecutionStream.js'

const encoder = new TextEncoder()

function streamResponse(chunks) {
    return new Response(new ReadableStream({
        start(controller) {
            for (const chunk of chunks) controller.enqueue(chunk)
            controller.close()
        },
    }))
}

test('reads coalesced events and preserves UTF-8 bytes split between network reads', async () => {
    const input = [
        'event: metadata\r\ndata: {"session_id":"abc"}\r\n\r\n',
        'event: tool_started\r\ndata: {"tool_name":"café"}\r\n\r\n',
        'event: done\r\ndata: {"status":\r\ndata: "completed"}\r\n\r\n',
    ].join('')
    const data = encoder.encode(input)
    const splitCharacter = data.indexOf(0xc3) + 1
    const frames = []

    await readExecutionStream(
        streamResponse([data.slice(0, 3), data.slice(3, splitCharacter), data.slice(splitCharacter)]),
        (event, payload) => frames.push([event, payload]),
    )

    assert.deepEqual(frames, [
        ['metadata', { session_id: 'abc' }],
        ['tool_started', { tool_name: 'café' }],
        ['done', { status: 'completed' }],
    ])
})

test('reports an interrupted stream before a terminal event', async () => {
    const incomplete = encoder.encode('event: metadata\ndata: {"session_id":"abc"}\n\n')
    await assert.rejects(readExecutionStream(streamResponse([incomplete]), () => {}), /before the run/)
})

test('correlates an operation outcome with the original start and persisted step', () => {
    const operations = {}
    const identity = { step_id: 'step-1', iteration: 2, sequence: 4 }
    recordOperation(operations, 'tool_started', {
        ...identity, tool_name: 'web_search', timestamp: 'start',
    })
    recordOperation(operations, 'tool_error', {
        ...identity, started_at: 'start', execution_time: 0.4, status: 'failed',
        error_code: 'execution_failed',
    })

    const persistedStep = toTimelineStep({
        ...identity, step_type: 'tool_execution', status: 'failed', execution_time: 0.4,
        started_at: 'start', input_data: { tool_name: 'web_search' },
        output_data: { error_code: 'execution_failed' },
    })
    assert.deepEqual(Object.keys(operations), ['step-1'])
    for (const field of ['step_type', 'status', 'execution_time', 'tool_name', 'error_code']) {
        assert.equal(operations['step-1'][field], persistedStep[field])
    }
})
