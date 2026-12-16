import { computed, onMounted, onUnmounted, ref } from 'vue'

import { readExecutionStream, recordOperation, toTimelineStep } from '@/composables/useExecutionStream'
import { useResearchStore } from '@/stores/researchStore'

export function useResearchWorkspace() {

    const researchStore = useResearchStore()
    const sessions = ref([])
    const executions = ref([])
    const artifacts = ref([])
    const currentRun = ref(null)
    const activeExecutionId = ref(null)
    const draft = ref('')
    const loadingSessions = ref(false)
    const loadingHistory = ref(false)
    const loadingExecution = ref(false)
    const running = ref(false)
    const sessionError = ref('')
    const historyError = ref('')
    const runError = ref('')
    const artifactError = ref('')
    let controller
    let historyRequest = 0
    let executionRequest = 0

    const activeSession = computed(() => sessions.value.find(
        session => session.id === researchStore.activeSessionId,
    ))
    const activeSessionId = computed(() => researchStore.activeSessionId)

    /**
     * Refresh the sidebar independently of execution and artifact details.
     */
    async function loadSessions() {
        loadingSessions.value = true
        sessionError.value = ''

        try {
            sessions.value = await researchStore.getSessions()
        } catch (error) {
            sessionError.value = error.message
        } finally {
            loadingSessions.value = false
        }
    }

    /**
     * Open an existing session and select its most recent execution.
     */
    async function selectSession(sessionId) {
        if (running.value) return

        resetWorkspace(sessionId)
        const requestId = historyRequest
        loadingHistory.value = true

        try {
            const history = await researchStore.getSessionExecutions(sessionId)

            if (requestId !== historyRequest) return
            executions.value = history
            if (history.length) await selectExecution(history[0])
        } catch (error) {
            if (requestId === historyRequest) historyError.value = error.message
        } finally {
            if (requestId === historyRequest) loadingHistory.value = false
        }

        if (requestId === historyRequest) await loadArtifacts(executions.value.map(run => run.id))
    }

    /**
     * Load the selected execution without letting an earlier selection replace it.
     */
    async function selectExecution(execution) {
        if (running.value) return

        const requestId = ++executionRequest
        activeExecutionId.value = execution.id
        currentRun.value = { ...execution, operations: {}, observedIterations: [] }
        loadingExecution.value = true
        runError.value = ''

        try {
            const [detail, steps] = await Promise.all([
                researchStore.getExecution(execution.id),
                researchStore.getExecutionSteps(execution.id),
            ])

            if (requestId !== executionRequest) return
            currentRun.value = {
                ...detail,
                operations: Object.fromEntries(steps.map(step => [step.step_id, toTimelineStep(step)])),
                observedIterations: [],
            }
        } catch (error) {
            if (requestId === executionRequest) runError.value = error.message
        } finally {
            if (requestId === executionRequest) loadingExecution.value = false
        }
    }

    /**
     * Discover documents for every run in the current session.
     */
    async function loadArtifacts(executionIds) {
        const requestId = historyRequest
        artifactError.value = ''
        const results = await Promise.allSettled(
            executionIds.map(id => researchStore.getExecutionArtifacts(id)),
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
    function resetWorkspace(sessionId = null) {
        historyRequest++
        executionRequest++
        researchStore.activeSessionId = sessionId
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
    function applyEvent(event, payload) {
        const run = currentRun.value

        switch (event) {
            case 'metadata':
                run.id = payload.execution_id
                run.created_at = payload.timestamp
                activeExecutionId.value = run.id
                researchStore.activeSessionId = payload.session_id
                if (!sessions.value.some(session => session.id === payload.session_id)) {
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
                recordOperation(run.operations, event, payload)
                break
            case 'artifact_created':
                artifacts.value.push({
                    ...payload.artifact,
                    executionId: run.id,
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
    async function submitResearch() {
        const message = draft.value.trim()
        if (!message || running.value) return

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
        runError.value = ''
        running.value = true
        draft.value = ''
        controller = new AbortController()

        try {
            const response = await researchStore.runResearch(
                message, researchStore.activeSessionId, controller.signal,
            )
            await readExecutionStream(response, applyEvent)
        } catch (error) {
            if (error.name === 'AbortError') {
                // A server-side cancellation can be persisted after the connection closes.
                currentRun.value.status = 'disconnected'
                runError.value = 'Disconnected from the run. Open the saved execution to check its outcome.'
            } else {
                currentRun.value.status = currentRun.value.id ? 'disconnected' : 'failed'
                runError.value = error.message
            }

            if (!currentRun.value.id) draft.value = message
        } finally {
            controller = undefined
            await refreshRunHistory()
            running.value = false
        }
    }

    /**
     * Replace live artifact metadata with the IDs available after the execution commits.
     */
    async function refreshRunHistory() {
        const sessionId = researchStore.activeSessionId
        const executionId = currentRun.value.id
        if (!sessionId || !executionId) return

        const refreshHistory = async () => {
            try {
                executions.value = await researchStore.getSessionExecutions(sessionId)
            } catch {
                historyError.value = 'Execution history could not be refreshed.'
            }
        }

        await Promise.all([loadSessions(), refreshHistory(), loadArtifacts([executionId])])
    }

    /**
     * Close the stream and allow the server to handle the disconnected request.
     */
    function stopResearch() {
        controller?.abort()
    }

    onMounted(loadSessions)
    onUnmounted(stopResearch)

    return {
        activeSession,
        activeSessionId,
        activeExecutionId,
        sessions,
        executions,
        artifacts,
        currentRun,
        draft,
        loadingSessions,
        loadingHistory,
        loadingExecution,
        running,
        sessionError,
        historyError,
        runError,
        artifactError,
        loadSessions,
        selectSession,
        selectExecution,
        resetWorkspace,
        submitResearch,
        stopResearch,
    }

}
