import { defineStore } from 'pinia'
import { ref } from 'vue'

import { apiUrl, checkResponse, request, requestJson } from '@/api/http'
import type AgentExecution from '@/interfaces/AgentExecution'
import type Session from '@/interfaces/Session'
import type SessionUpdate from '@/interfaces/SessionUpdate'

export const useSessionStore = defineStore('session', () => {

    const activeSessionId = ref<string | null>(null)

    /**
     * Retrieve research sessions in descending activity order.
     */
    async function getSessions(): Promise<Session[]> {
        return requestJson<Session[]>('/sessions')
    }

    /**
     * Retrieve executions belonging to the selected session.
     */
    async function getSessionExecutions(sessionId: string): Promise<AgentExecution[]> {
        return requestJson<AgentExecution[]>(`/sessions/${sessionId}/executions`)
    }

    /**
     * Save the new session title and return the updated session metadata.
     */
    async function updateSessionTitle(sessionId: string, sessionUpdate: SessionUpdate): Promise<Session> {
        const response = await fetch(apiUrl(`/sessions/${sessionId}`), {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(sessionUpdate),
        })
        await checkResponse(response)
        return response.json() as Promise<Session>
    }

    /**
     * Wait for the backend to delete the session and its associated data.
     */
    async function deleteSession(sessionId: string): Promise<void> {
        await request(`/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' })
    }

    return {
        activeSessionId,
        getSessions,
        getSessionExecutions,
        updateSessionTitle,
        deleteSession,
    }

})
