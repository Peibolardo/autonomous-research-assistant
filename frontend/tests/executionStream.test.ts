import assert from 'node:assert/strict'
import { test } from 'node:test'

import { readExecutionStream, recordOperation, toTimelineStep } from '../src/composables/useExecutionStream.js'

import type ExecutionEvent from '../src/interfaces/ExecutionEvent.js'
import type { TimelineStep } from '../src/interfaces/Workspace.js'

const encoder = new TextEncoder()

function streamResponse(chunks: Uint8Array<ArrayBuffer>[]): Response {
    return new Response(new ReadableStream({
        start(controller) {
            for (const chunk of chunks) controller.enqueue(chunk)
            controller.close()
        },
    }))
}

test('reads coalesced events and preserves UTF-8 bytes split between network reads', async () => {
    const input = [
        'event: metadata\r\ndata: {"type":"metadata","execution_id":"run","timestamp":"start","session_id":"abc"}\r\n\r\n',
        'event: tool_started\r\ndata: {"type":"tool_started","execution_id":"run","timestamp":"start","step_id":"step","sequence":1,"iteration":1,"tool_call_id":"call","tool_name":"café"}\r\n\r\n',
        'event: error\r\ndata: {"type":"error","execution_id":"run","timestamp":"end","status":\r\ndata: "failed","termination_reason":null,"error":"Test error"}\r\n\r\n',
    ].join('')
    const data = encoder.encode(input)
    const splitCharacter = data.indexOf(0xc3) + 1
    const frames: ExecutionEvent[] = []

    await readExecutionStream(
        streamResponse([data.slice(0, 3), data.slice(3, splitCharacter), data.slice(splitCharacter)]),
        event => frames.push(event),
    )

    assert.deepEqual(frames.map(event => event.type), ['metadata', 'tool_started', 'error'])
    const [metadata, tool, terminal] = frames
    assert.equal(metadata?.type === 'metadata' && metadata.session_id, 'abc')
    assert.equal(tool?.type === 'tool_started' && tool.tool_name, 'café')
    assert.equal(terminal?.type === 'error' && terminal.status, 'failed')
})

test('reports an interrupted stream before a terminal event', async () => {
    const incomplete = encoder.encode('event: metadata\ndata: {"type":"metadata","execution_id":"run","timestamp":"start","session_id":"abc"}\n\n')
    await assert.rejects(readExecutionStream(streamResponse([incomplete]), () => {}), /before the run/)
})

test('correlates an operation outcome with the original start and persisted step', () => {
    const operations: Record<string, TimelineStep> = {}
    const identity = { step_id: 'step-1', iteration: 2, sequence: 4 }
    recordOperation(operations, {
        ...identity, type: 'tool_started', execution_id: 'run', timestamp: 'start',
        tool_name: 'web_search', tool_call_id: 'call',
    })
    recordOperation(operations, {
        ...identity, type: 'tool_error', execution_id: 'run', timestamp: 'end',
        tool_name: 'web_search', tool_call_id: 'call', step_type: 'tool_execution',
        started_at: 'start', execution_time: 0.4, status: 'failed',
        error_code: 'execution_failed',
    })

    const persistedStep = toTimelineStep({
        ...identity, step_type: 'tool_execution', status: 'failed', execution_time: 0.4,
        token_usage: null, started_at: 'start', input_data: { tool_name: 'web_search' },
        output_data: { error_code: 'execution_failed' },
    })
    assert.deepEqual(Object.keys(operations), ['step-1'])
    const operation = operations['step-1']
    assert.ok(operation)
    for (const field of ['step_type', 'status', 'execution_time', 'tool_name', 'error_code'] as const) {
        assert.equal(operation[field], persistedStep[field])
    }
})

test('correlates a streamed evaluation rejection and preserves it when reconstructing history', async () => {
    const operations: Record<string, TimelineStep> = {}
    const identity = { step_id: 'evaluation-1', iteration: 2, sequence: 4 }
    const result = {
        passed: false,
        score: 6.5,
        feedback: 'Add a source for the population estimate.',
        missing_requirements: ['Sources'],
        unsupported_claims: ['Population estimate'],
    }
    const usage = { input_tokens: 90, output_tokens: 30, total_tokens: 120, reasoning_tokens: 0, cached_tokens: 0 }
    const input = [
        { ...identity, type: 'llm_started', step_type: 'evaluation', execution_id: 'run', timestamp: 'start' },
        {
            ...identity, type: 'evaluation', step_type: 'evaluation', execution_id: 'run', timestamp: 'end',
            started_at: 'start', execution_time: 0.6, status: 'completed', token_usage: usage, evaluation_result: result,
        },
        {
            type: 'done', execution_id: 'run', timestamp: 'end', status: 'completed',
            response: { status: 'completed', usage: { ...usage, total_tokens: 450 } },
        },
    ].map(event => `event: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`).join('')
    const seen: string[] = []

    await readExecutionStream(streamResponse([encoder.encode(input)]), event => {
        if (event.type === 'llm_started' || event.type === 'evaluation') {
            recordOperation(operations, event)
            seen.push(operations[event.step_id]?.status ?? '')
        } else if (event.type === 'done') {
            assert.equal(event.response.usage?.total_tokens, 450)
            assert.equal(event.status, 'completed')
        }
    })

    const persistedStep = toTimelineStep({
        ...identity, step_type: 'evaluation', status: 'completed', execution_time: 0.6,
        token_usage: usage, started_at: 'start', input_data: null,
        output_data: { evaluation_result: result },
    })
    assert.deepEqual(seen, ['running', 'completed'])
    assert.deepEqual(Object.keys(operations), ['evaluation-1'])
    const liveStep = operations['evaluation-1']
    assert.ok(liveStep)
    for (const field of ['step_type', 'status', 'execution_time', 'token_usage', 'evaluation_result'] as const) {
        assert.deepEqual(liveStep[field], persistedStep[field])
    }
    assert.equal(persistedStep.evaluation_result?.passed, false)
})

test('keeps a failed evaluation call and history without an evaluation result usable', () => {
    const operations: Record<string, TimelineStep> = {}
    const identity = { step_id: 'evaluation-1', iteration: 2, sequence: 4 }
    recordOperation(operations, {
        ...identity, type: 'llm_error', step_type: 'evaluation', status: 'failed',
        execution_id: 'run', started_at: 'start', timestamp: 'end', execution_time: 0.3,
        error_code: 'provider', token_usage: null,
    })
    const persistedStep = toTimelineStep({
        ...identity, step_type: 'evaluation', status: 'failed', execution_time: 0.3,
        token_usage: null, started_at: 'start', input_data: null, output_data: { error_code: 'provider' },
    })
    assert.equal(operations['evaluation-1']?.status, persistedStep.status)
    assert.equal(operations['evaluation-1']?.error_code, persistedStep.error_code)
    assert.equal(persistedStep.evaluation_result, undefined)
})
