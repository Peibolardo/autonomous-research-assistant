import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useResearchStore = defineStore('research', () => {

    const baseUrl = (import.meta.env.VITE_BACKEND_URL || '/api').replace(/\/+$/, '')
    const activeSessionId = ref(null)

    /**
     * Fetch an API response and surface FastAPI's public error details.
     */
    async function request(path, options) {
        const response = await fetch(`${baseUrl}${path}`, options)

        if (!response.ok) {
            const payload = await response.json().catch(() => null)
            const detail = payload?.error ?? payload?.detail
            const message = Array.isArray(detail) ? detail.map(issue => issue.msg).join('. ') : detail
            throw new Error(typeof message === 'string' ? message : `Request failed (HTTP ${response.status}).`)
        }

        return response
    }

    /**
     * Retrieve research sessions in descending activity order.
     */
    async function getSessions() {
        return (await request('/sessions')).json()
    }

    /**
     * Retrieve executions belonging to the selected session.
     */
    async function getSessionExecutions(sessionId) {
        return (await request(`/sessions/${sessionId}/executions`)).json()
    }

    /**
     * Retrieve the stored run outcome and aggregate metrics.
     */
    async function getExecution(executionId) {
        return (await request(`/executions/${executionId}`)).json()
    }

    /**
     * Retrieve the persisted steps for one execution.
     */
    async function getExecutionSteps(executionId) {
        return (await request(`/executions/${executionId}/steps`)).json()
    }

    /**
     * Retrieve artifact metadata for one execution.
     */
    async function getExecutionArtifacts(executionId) {
        return (await request(`/executions/${executionId}/artifacts`)).json()
    }

    /**
     * Return the backend's download URL for a persisted artifact.
     */
    function getArtifactUrl(artifactId) {
        return `${baseUrl}/artifacts/${artifactId}/download`
    }

    /**
     * Read Markdown from the same endpoint used for downloading.
     */
    async function getArtifactContent(artifactId) {
        return (await request(`/artifacts/${artifactId}/download`)).text()
    }

    /**
     * Submit a request and return the response stream to the composable.
     */
    async function runResearch(message, sessionId, signal) {
        return request('/agent/run', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
            body: JSON.stringify({ message, session_id: sessionId }),
            signal,
        })
    }

    return {
        activeSessionId,
        getSessions,
        getSessionExecutions,
        getExecution,
        getExecutionSteps,
        getExecutionArtifacts,
        getArtifactUrl,
        getArtifactContent,
        runResearch,
    }

})
