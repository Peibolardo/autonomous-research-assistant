import { defineStore } from 'pinia'
import { ref } from 'vue'

import { requestJson } from '@/api/http'
import type AgentExecution from '@/interfaces/AgentExecution'
import type Session from '@/interfaces/Session'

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

    return {
        activeSessionId,
        getSessions,
        getSessionExecutions,
    }

})
