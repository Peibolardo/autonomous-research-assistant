import { after, before, test } from 'node:test'
import assert from 'node:assert/strict'

import { createPinia, type Pinia } from 'pinia'
import { createServer, type ViteDevServer } from 'vite'
import { createSSRApp } from 'vue'
import { renderToString, type SSRContext } from 'vue/server-renderer'

import { formatIntegrationName, formatLabel } from '../src/components/workspaceFormat.js'

import type { useMcpIntegrations } from '../src/composables/useMcpIntegrations'
import type { useResearchWorkspace } from '../src/composables/useResearchWorkspace'
import type { McpServer } from '../src/interfaces/McpIntegration'
import type Session from '../src/interfaces/Session'

let vite: ViteDevServer

before(async () => {
    vite = await createServer({ server: { middlewareMode: true, ws: false, watch: null }, appType: 'custom' })
})
after(async () => vite?.close())

const first: Session = { id: 'first', title: 'First research', created_at: '2026-12-01', updated_at: '2026-12-01', summary: null }
const second: Session = { ...first, id: 'second', title: 'Second research' }
const ara: McpServer = {
    name: 'ara', description: 'Built-in integration', url: 'http://localhost:8000/mcp/',
    enabled: true, requires_auth: false, has_credentials: false, available: true,
}
const github: McpServer = {
    ...ara, name: 'github', description: 'GitHub integration', url: 'https://example.test/mcp/',
    enabled: false, requires_auth: true, available: false,
}

function deferred<T>() {
    let finish!: (value: T) => void
    const promise = new Promise<T>(resolve => { finish = resolve })
    return { promise, finish }
}

/**
 * Load the real composable and its stores through Vite so the app aliases and API helper are used.
 */
async function setupState<T>(path: string, name: string, pinia = createPinia()): Promise<T> {
    const module = await vite.ssrLoadModule(path)
    let state: T
    const app = createSSRApp({
        setup() {
            state = (module[name] as () => T)()
            return () => null
        },
    })
    app.use(pinia)
    await renderToString(app)
    return state!
}

const workspaceState = () => setupState<ReturnType<typeof useResearchWorkspace>>(
    '/src/composables/useResearchWorkspace.ts', 'useResearchWorkspace',
)
const integrationState = (pinia?: Pinia) => setupState<ReturnType<typeof useMcpIntegrations>>(
    '/src/composables/useMcpIntegrations.ts', 'useMcpIntegrations', pinia,
)

function url(input: RequestInfo | URL): string {
    return String(input).replace(/^\/api\b/, '')
}

test('deletion waits for confirmation, rejects duplicates, and clears only the selected session', async context => {
    const deleting = deferred<Response>()
    let deletions = 0
    context.mock.method(globalThis, 'fetch', (input: RequestInfo | URL, options?: RequestInit) => {
        if (url(input) === '/sessions') return Promise.resolve(Response.json([first, second]))
        if (url(input) === '/sessions/first/executions') return Promise.resolve(Response.json([]))
        assert.equal(url(input), '/sessions/first')
        assert.equal(options?.method, 'DELETE')
        deletions++
        return deleting.promise
    })
    const workspace = await workspaceState()
    await workspace.loadSessions()
    await workspace.selectSession(first.id)
    workspace.draft.value = 'There is a follow-up draft'

    const pending = workspace.deleteSession(first.id)
    await workspace.deleteSession(first.id)
    assert.equal(deletions, 1)
    assert.ok(workspace.pendingSessionDeletes.value.has(first.id))
    assert.ok(workspace.activeSessionDeleting.value)
    assert.deepEqual(workspace.sessions.value, [first, second])
    await workspace.submitResearch()
    assert.equal(workspace.running.value, false)

    deleting.finish(new Response(null, { status: 204 }))
    await pending
    assert.equal(workspace.activeSessionId.value, null)
    assert.equal(workspace.draft.value, '')
    assert.deepEqual(workspace.sessions.value, [second])
    assert.equal(workspace.pendingSessionDeletes.value.size, 0)
    await workspace.loadSessions()
    assert.deepEqual(workspace.sessions.value, [second])
})

test('failed deletion keeps the selected session and reports the error, and rename still updates it', async context => {
    context.mock.method(globalThis, 'fetch', (input: RequestInfo | URL, options?: RequestInit) => {
        if (url(input) === '/sessions') return Promise.resolve(Response.json([first, second]))
        if (url(input) === '/sessions/second/executions') return Promise.resolve(Response.json([]))
        assert.equal(url(input), '/sessions/second')
        if (options?.method === 'DELETE') {
            return Promise.resolve(Response.json({ error: 'Could not delete the session.' }, { status: 500 }))
        }
        assert.equal(options?.method, 'PATCH')
        assert.deepEqual(JSON.parse(String(options?.body)), { title: 'Renamed' })
        return Promise.resolve(Response.json({ ...second, title: 'Renamed' }))
    })
    const workspace = await workspaceState()
    await workspace.loadSessions()
    await workspace.selectSession(second.id)
    await workspace.deleteSession(second.id)
    assert.equal(workspace.sessionActionError.value, 'Could not delete the session.')
    assert.equal(workspace.activeSessionId.value, second.id)
    assert.equal(workspace.pendingSessionDeletes.value.size, 0)
    await workspace.renameSession(second.id, { title: 'Renamed' })
    assert.deepEqual(workspace.sessions.value, [first, { ...second, title: 'Renamed' }])
    assert.equal(workspace.activeSession.value?.title, 'Renamed')
})

test('deleting another session preserves the selected workspace and draft', async context => {
    context.mock.method(globalThis, 'fetch', (input: RequestInfo | URL, options?: RequestInit) => {
        if (url(input) === '/sessions') return Promise.resolve(Response.json([first, second]))
        if (url(input) === '/sessions/second/executions') return Promise.resolve(Response.json([]))
        assert.equal(url(input), '/sessions/first')
        assert.equal(options?.method, 'DELETE')
        return Promise.resolve(new Response(null, { status: 204 }))
    })
    const workspace = await workspaceState()
    await workspace.loadSessions()
    await workspace.selectSession(second.id)
    workspace.draft.value = 'Keep this draft'
    await workspace.deleteSession(first.id)
    assert.equal(workspace.activeSessionId.value, second.id)
    assert.equal(workspace.draft.value, 'Keep this draft')
    assert.deepEqual(workspace.sessions.value, [second])
})

test('deletion leaves an active SSE stream running through its terminal event', async context => {
    const deleting = deferred<Response>()
    const started = deferred<void>()
    let stream!: ReadableStreamDefaultController<Uint8Array>
    let signal: AbortSignal | undefined
    context.mock.method(globalThis, 'fetch', (input: RequestInfo | URL, options?: RequestInit) => {
        if (url(input) === '/sessions') return Promise.resolve(Response.json([first, second]))
        if (url(input) === '/sessions/first/executions') return Promise.resolve(Response.json([]))
        if (url(input) === '/agent/run') {
            signal = options?.signal ?? undefined
            started.finish()
            return Promise.resolve(new Response(new ReadableStream<Uint8Array>({
                start(controller) { stream = controller },
            })))
        }
        assert.equal(url(input), '/sessions/first')
        assert.equal(options?.method, 'DELETE')
        return deleting.promise
    })
    const workspace = await workspaceState()
    await workspace.loadSessions()
    await workspace.selectSession(first.id)
    workspace.draft.value = 'Continue'
    const run = workspace.submitResearch()
    await started.promise
    const pending = workspace.deleteSession(first.id)
    deleting.finish(new Response(null, { status: 204 }))
    await pending

    assert.equal(signal?.aborted, false)
    assert.equal(workspace.running.value, true)
    assert.equal(workspace.activeSessionId.value, first.id)
    const activeRun = workspace.currentRun.value
    assert.equal(activeRun?.status, 'running')

    const metadata = { type: 'metadata', session_id: first.id, execution_id: 'run', timestamp: '2026-12-01' }
    const done = { type: 'done', execution_id: 'run', status: 'completed', response: { content: 'Finished' } }
    stream.enqueue(new TextEncoder().encode(
        `event: metadata\ndata: ${JSON.stringify(metadata)}\n\nevent: done\ndata: ${JSON.stringify(done)}\n\n`,
    ))
    stream.close()
    await run
    assert.equal(activeRun?.status, 'completed')
    assert.equal(activeRun?.final_response, 'Finished')
    assert.equal(workspace.running.value, false)
    assert.equal(workspace.activeSessionId.value, null)
    assert.deepEqual(workspace.sessions.value, [second])
})

test('integration catalog shares one request and caches a successful empty result until refresh', async context => {
    const listing = deferred<Response>()
    let lists = 0
    context.mock.method(globalThis, 'fetch', (input: RequestInfo | URL) => {
        assert.equal(url(input), '/mcp-servers')
        lists++
        if (lists === 1) return listing.promise
        return Promise.resolve(Response.json(lists === 2 ? [] : [ara, github]))
    })
    const pinia = createPinia()
    const integrations = await integrationState(pinia)
    const otherConsumer = await integrationState(pinia)
    const loading = integrations.loadServers()
    assert.equal(otherConsumer.loading.value, true)
    assert.equal(otherConsumer.loaded.value, false)
    await otherConsumer.loadServers(true)
    assert.equal(lists, 1)
    listing.finish(Response.json({ error: 'Try again.' }, { status: 503 }))
    await loading
    assert.equal(otherConsumer.loading.value, false)
    assert.equal(otherConsumer.error.value, 'Try again.')
    await otherConsumer.loadServers()
    assert.equal(lists, 1)

    await otherConsumer.loadServers(true)
    assert.deepEqual(integrations.servers.value, [])
    assert.equal(integrations.loaded.value, true)
    assert.equal(integrations.error.value, '')
    await integrations.loadServers()
    assert.equal(lists, 2)
    await integrations.loadServers(true)
    assert.deepEqual(otherConsumer.servers.value, [ara, github])
    assert.equal(lists, 3)
})

test('integration actions apply confirmed changes and keep connectivity separate from tool inspection', async context => {
    let enabled = true
    let credentialCalls = 0
    let tests = 0
    let inspections = 0
    const token = 'mock-write-only-value'
    context.mock.method(globalThis, 'fetch', (input: RequestInfo | URL, options?: RequestInit) => {
        switch (url(input)) {
            case '/mcp-servers':
                return Promise.resolve(Response.json([ara, github]))
            case '/mcp-servers/ara':
                assert.equal(options?.method, 'PATCH')
                enabled = !enabled
                assert.deepEqual(JSON.parse(String(options?.body)), { enabled })
                return Promise.resolve(Response.json({ ...ara, enabled, available: enabled }))
            case '/mcp-servers/github/credentials':
                assert.equal(options?.method, 'PUT')
                assert.deepEqual(JSON.parse(String(options?.body)), { token })
                if (++credentialCalls === 1) {
                    return Promise.resolve(Response.json({ error: token }, { status: 422 }))
                }
                return Promise.resolve(Response.json({
                    ...github, enabled: true, has_credentials: true, available: true,
                }))
            case '/mcp-servers/github/test':
                assert.equal(options?.method, 'POST')
                return Promise.resolve(Response.json({ success: ++tests === 2 }))
            case '/mcp-servers/github/tools':
                if (++inspections === 1) {
                    return Promise.resolve(Response.json({ error: 'Tools are unavailable.' }, { status: 503 }))
                }
                return Promise.resolve(Response.json([
                    { name: 'add_comment_to_pending_review', description: 'Add a review comment', input_schema: {} },
                ]))
            default:
                throw new Error('Unexpected mocked endpoint')
        }
    })
    const pinia = createPinia()
    const integrations = await integrationState(pinia)
    await integrations.loadServers()
    const updating = integrations.updateEnabled(ara)
    assert.equal(integrations.feedback.ara.pending, 'enablement')
    await updating
    assert.ok(!integrations.servers.value[0].enabled)
    await integrations.updateEnabled(integrations.servers.value[0])
    assert.ok(integrations.servers.value[0].enabled)

    assert.equal(await integrations.saveCredential('github', token), false)
    assert.equal(integrations.feedback.github.error, 'The credential could not be saved. Check it and try again.')
    assert.equal(integrations.servers.value[1].has_credentials, false)
    assert.equal(await integrations.saveCredential('github', token), true)
    assert.equal(integrations.servers.value[1].has_credentials, true)
    assert.equal(integrations.feedback.github.message, 'Credential saved.')
    assert.ok(!JSON.stringify(pinia.state.value).includes(token))

    await integrations.testConnection('github')
    assert.equal(integrations.feedback.github.error, 'The connection test did not succeed.')
    await integrations.testConnection('github')
    assert.equal(integrations.feedback.github.message, 'Connection test passed.')
    const inspection = integrations.inspectTools('github')
    assert.equal(integrations.feedback.github.pending, 'tools')
    assert.equal(await inspection, false)
    assert.equal(integrations.feedback.github.error, 'Tools are unavailable.')
    assert.equal(Object.hasOwn(integrations.toolsByServer, 'github'), false)
    assert.equal(await integrations.inspectTools('github'), true)
    const tools = integrations.toolsByServer.github
    assert.equal(tools?.[0].description, 'Add a review comment')
    assert.equal(tools?.[0].name, 'add_comment_to_pending_review')
    await integrations.testConnection('github')
    assert.equal(integrations.toolsByServer.github, tools)
    assert.equal(await integrations.saveCredential('github', token), true)
    assert.equal(integrations.toolsByServer.github, tools)
    await integrations.loadServers()
    assert.equal(integrations.servers.value[1].has_credentials, true)
})

test('integration and remote tool labels preserve technical identifiers', () => {
    assert.equal(formatIntegrationName(github.name), 'GitHub')
    assert.equal(formatIntegrationName(ara.name), 'ARA')
    assert.equal(formatIntegrationName('custom_server'), 'custom_server')
    assert.equal(formatLabel('add_comment_to_pending_review'), 'Add comment to pending review')
})

test('settings start with closed tools and credential controls even after previous inspection', async () => {
    const { default: SettingsDialog } = await vite.ssrLoadModule('/src/components/IntegrationSettingsDialog.vue')
    const props = {
        loading: false,
        saveCredential: async () => true,
        inspectTools: async () => true,
        tools: [{ name: 'previous_tool', description: 'Previous inspection', input_schema: {} }],
    }

    for (const [server, tokenAction] of [
        [github, 'Configure token'],
        [{ ...github, has_credentials: true }, 'Replace token'],
        [ara, null],
    ] as const) {
        const context: SSRContext = {}
        await renderToString(createSSRApp(SettingsDialog, { ...props, server }), context)
        const dialog = context.teleports?.body ?? ''
        assert.match(dialog, /Inspect tools/)
        assert.doesNotMatch(dialog, /Hide tools|Previous inspection|type="password"/)
        if (tokenAction) assert.ok(dialog.includes(tokenAction))
        else assert.doesNotMatch(dialog, /Configure token|Replace token/)
    }
})
