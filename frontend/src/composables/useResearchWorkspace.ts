import { computed, onMounted, onUnmounted, ref } from 'vue'

import { readExecutionStream, recordOperation, toTimelineStep } from '@/composables/useExecutionStream'
import type AgentExecution from '@/interfaces/AgentExecution'
import type ExecutionEvent from '@/interfaces/ExecutionEvent'
import type SessionUpdate from '@/interfaces/SessionUpdate'
import type { EvaluationMetrics, SessionListItem, WorkspaceArtifact, WorkspaceRun } from '@/interfaces/Workspace'
import { useAgentStore } from '@/stores/agentStore'
import { useArtifactStore } from '@/stores/artifactStore'
import { useExecutionStore } from '@/stores/executionStore'
import { useSessionStore } from '@/stores/sessionStore'

export function useResearchWorkspace() {

    const agentStore = useAgentStore()
    const artifactStore = useArtifactStore()
    const executionStore = useExecutionStore()
    const sessionStore = useSessionStore()
    const sessions = ref<SessionListItem[]>([])
    const executions = ref<AgentExecution[]>([])
    const artifacts = ref<WorkspaceArtifact[]>([])
    const currentRun = ref<WorkspaceRun | null>(null)
    const activeExecutionId = ref<string | null>(null)
    const draft = ref('')
    const loadingSessions = ref(false)
    const loadingHistory = ref(false)
    const loadingExecution = ref(false)
    const running = ref(false)
    const sessionError = ref('')
    const sessionActionError = ref('')
    const pendingSessionDeletes = ref(new Set<string>())
    const deletedSessionIds = new Set<string>()
    const historyError = ref('')
    const runError = ref('')
    const artifactError = ref('')
    let controller: AbortController | undefined
    let historyRequest = 0
    let executionRequest = 0

    const activeSession = computed(() => sessions.value.find(
        session => session.id === sessionStore.activeSessionId,
    ))
    const activeSessionId = computed(() => sessionStore.activeSessionId)
    const activeSessionDeleting = computed(() => (
        activeSessionId.value !== null && pendingSessionDeletes.value.has(activeSessionId.value)
    ))

    // Evaluation steps supply only the breakdown. The backend already includes them in run totals.
    const evaluationMetrics = computed<EvaluationMetrics>(() => {
        const metrics: EvaluationMetrics = { duration: null, tokens: null }

        for (const step of Object.values(currentRun.value?.operations ?? {})) {
            if (step.step_type !== 'evaluation') continue
            if (step.execution_time != null) {
                metrics.duration = (metrics.duration ?? 0) + step.execution_time
            }
            if (step.token_usage) {
                metrics.tokens = (metrics.tokens ?? 0) + step.token_usage.total_tokens
            }
        }

        return metrics
    })

    /**
     * Refresh the sidebar independently of execution and artifact details.
     */
    async function loadSessions(): Promise<void> {
        loadingSessions.value = true
        sessionError.value = ''

        try {
            const loaded = await sessionStore.getSessions()
            // A list request started before DELETE can still contain the deleted session.
            sessions.value = loaded.filter(session => !deletedSessionIds.has(session.id))
        } catch (error) {
            sessionError.value = error instanceof Error ? error.message : String(error)
        } finally {
            loadingSessions.value = false
        }
    }

    /**
     * Apply the saved title to the shared session list so both panels reflect the rename.
     */
    async function renameSession(sessionId: string, update: SessionUpdate): Promise<void> {
        const updated = await sessionStore.updateSessionTitle(sessionId, update)
        sessions.value = sessions.value.map(session => session.id === updated.id ? updated : session)
    }

    /**
     * Remove a session only after confirmation from the backend. A deletion
     * queued behind research leaves that session's stream running to completion.
     */
    async function deleteSession(sessionId: string): Promise<void> {
        if (pendingSessionDeletes.value.has(sessionId) || deletedSessionIds.has(sessionId)) return
        pendingSessionDeletes.value.add(sessionId)
        sessionActionError.value = ''

        try {
            await sessionStore.deleteSession(sessionId)
            deletedSessionIds.add(sessionId)
            sessions.value = sessions.value.filter(session => session.id !== sessionId)
            if (sessionStore.activeSessionId === sessionId && !running.value) resetWorkspace()
        } catch (error) {
            sessionActionError.value = error instanceof Error ? error.message : 'The session could not be deleted.'
        } finally {
            pendingSessionDeletes.value.delete(sessionId)
        }
    }

    /**
     * Open an existing session and select its most recent execution.
     */
    async function selectSession(sessionId: string): Promise<void> {
        if (running.value) return

        resetWorkspace(sessionId)
        const requestId = historyRequest
        loadingHistory.value = true

        try {
            const history = await sessionStore.getSessionExecutions(sessionId)

            if (requestId !== historyRequest) return
            executions.value = history
            if (history.length) await selectExecution(history[0])
        } catch (error) {
            if (requestId === historyRequest) historyError.value = error instanceof Error ? error.message : String(error)
        } finally {
            if (requestId === historyRequest) loadingHistory.value = false
        }

        if (requestId === historyRequest) await loadArtifacts(executions.value.map(run => run.id))
    }

    /**
     * Load the selected execution without letting an earlier selection replace it.
     */
    async function selectExecution(execution: AgentExecution): Promise<void> {
        if (running.value) return

        const requestId = ++executionRequest
        activeExecutionId.value = execution.id
        currentRun.value = { ...execution, operations: {}, observedIterations: [] }
        loadingExecution.value = true
        runError.value = ''

        try {
            const [detail, steps] = await Promise.all([
                executionStore.getExecution(execution.id),
                executionStore.getExecutionSteps(execution.id),
            ])

            if (requestId !== executionRequest) return
            currentRun.value = {
                ...detail,
                operations: Object.fromEntries(steps.map(step => [step.step_id, toTimelineStep(step)])),
                observedIterations: [],
            }
        } catch (error) {
            if (requestId === executionRequest) runError.value = error instanceof Error ? error.message : String(error)
        } finally {
            if (requestId === executionRequest) loadingExecution.value = false
        }
    }

    /**
     * Discover documents for every run in the current session.
     */
    async function loadArtifacts(executionIds: string[]): Promise<void> {
        const requestId = historyRequest
        artifactError.value = ''
        const results = await Promise.allSettled(
            executionIds.map(id => artifactStore.getExecutionArtifacts(id)),
        )

        if (requestId !== historyRequest) return

        for (const [index, result] of results.entries()) {
            if (result.status === 'rejected') {
                artifactError.value = 'Some reports could not be loaded.'
                continue
            }

            const executionId = executionIds[index]
            const existing = artifacts.value.filter(artifact => artifact.executionId !== executionId)
            artifacts.value = [
                ...existing,
                ...result.value.map(artifact => ({
                    ...artifact,
                    executionId,
                    operationId: artifacts.value.find(
                        live => live.executionId === executionId && live.file_path === artifact.file_path,
                    )?.operationId,
                })),
            ]
        }
    }

    /**
     * Reset local selection. The first request will create a new backend session.
     */
    function resetWorkspace(sessionId: string | null = null): void {
        historyRequest++
        executionRequest++
        sessionStore.activeSessionId = sessionId
        executions.value = []
        artifacts.value = []
        currentRun.value = null
        activeExecutionId.value = null
        draft.value = ''
        loadingHistory.value = false
        loadingExecution.value = false
        historyError.value = ''
        runError.value = ''
        artifactError.value = ''
    }

    /**
     * Match live operation events and retain the result until the user changes runs.
     */
    function applyEvent(payload: ExecutionEvent): void {
        const run = currentRun.value

        if (!run) return

        switch (payload.type) {
            case 'metadata':
                run.id = payload.execution_id
                run.created_at = payload.timestamp
                activeExecutionId.value = run.id
                sessionStore.activeSessionId = payload.session_id
                if (!deletedSessionIds.has(payload.session_id)
                    && !sessions.value.some(session => session.id === payload.session_id)) {
                    sessions.value.unshift({
                        id: payload.session_id,
                        title: run.request_message.slice(0, 255),
                        updated_at: payload.timestamp,
                    })
                }
                break
            case 'iteration_started':
                if (!run.observedIterations.includes(payload.iteration)) {
                    run.observedIterations.push(payload.iteration)
                }
                break
            case 'llm_started':
            case 'llm_completed':
            case 'llm_error':
            case 'tool_started':
            case 'tool_completed':
            case 'tool_error':
            case 'context_compressed':
            case 'evaluation':
                recordOperation(run.operations, payload)
                break
            case 'artifact_created':
                artifacts.value.push({
                    ...payload.artifact,
                    executionId: payload.execution_id,
                    operationId: payload.operation_id,
                })
                break
            case 'done':
                Object.assign(run, {
                    ...payload.response,
                    id: payload.execution_id,
                    status: payload.status,
                    completed_at: payload.timestamp,
                    final_response: payload.response.content,
                    token_usage: payload.response.usage,
                })
                break
            case 'error':
                run.status = payload.status
                run.termination_reason = payload.termination_reason
                run.completed_at = payload.timestamp
                runError.value = payload.error
                break
        }
    }

    /**
     * Start a run in the current session and reconcile it with persisted data after SSE.
     */
    async function submitResearch(): Promise<void> {
        const message = draft.value.trim()
        if (!message || running.value || activeSessionDeleting.value) return

        executionRequest++
        loadingExecution.value = false
        activeExecutionId.value = null
        currentRun.value = {
            id: null,
            status: 'running',
            request_message: message,
            operations: {},
            observedIterations: [],
        }
        const run = currentRun.value
        runError.value = ''
        running.value = true
        draft.value = ''
        controller = new AbortController()

        try {
            const response = await agentStore.runResearch(
                { message, session_id: sessionStore.activeSessionId }, controller.signal,
            )
            await readExecutionStream(response, applyEvent)
        } catch (error) {
            if ((error instanceof Error || error instanceof DOMException) && error.name === 'AbortError') {
                // A server-side cancellation can be persisted after the connection closes.
                run.status = 'disconnected'
                runError.value = 'Disconnected from the run. Open the saved execution to check its outcome.'
            } else {
                run.status = run.id ? 'disconnected' : 'failed'
                runError.value = error instanceof Error ? error.message : String(error)
            }

            if (!run.id) draft.value = message
        } finally {
            controller = undefined
            await refreshRunHistory()
            running.value = false
            const sessionId = sessionStore.activeSessionId
            if (sessionId && deletedSessionIds.has(sessionId)) resetWorkspace()
        }
    }

    /**
     * Replace live artifact metadata with the IDs available after the execution commits.
     */
    async function refreshRunHistory(): Promise<void> {
        const sessionId = sessionStore.activeSessionId
        const executionId = currentRun.value?.id
        if (!sessionId || !executionId || deletedSessionIds.has(sessionId)) return

        const refreshHistory = async (): Promise<void> => {
            try {
                const history = await sessionStore.getSessionExecutions(sessionId)
                if (!deletedSessionIds.has(sessionId)) executions.value = history
            } catch {
                if (deletedSessionIds.has(sessionId)) return
                historyError.value = 'Execution history could not be refreshed.'
            }
        }

        await Promise.all([loadSessions(), refreshHistory(), loadArtifacts([executionId])])
    }

    /**
     * Close the stream and allow the server to handle the disconnected request.
     */
    function stopResearch(): void {
        controller?.abort()
    }

    onMounted(loadSessions)
    onUnmounted(stopResearch)

    return {
        activeSession,
        activeSessionId,
        activeSessionDeleting,
        activeExecutionId,
        sessions,
        executions,
        artifacts,
        currentRun,
        evaluationMetrics,
        draft,
        loadingSessions,
        loadingHistory,
        loadingExecution,
        running,
        sessionError,
        sessionActionError,
        pendingSessionDeletes,
        historyError,
        runError,
        artifactError,
        loadSessions,
        renameSession,
        deleteSession,
        selectSession,
        selectExecution,
        resetWorkspace,
        submitResearch,
        stopResearch,
    }

}
