import { defineStore } from 'pinia'

import { request } from '@/api/http'
import type AgentRequest from '@/interfaces/AgentRequest'

export const useAgentStore = defineStore('agent', () => {

    /**
     * Submit a request and return the response stream to the composable.
     */
    async function runResearch(agentRequest: AgentRequest, signal: AbortSignal): Promise<Response> {
        return request('/agent/run', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
            body: JSON.stringify(agentRequest),
            signal,
        })
    }

    return { runResearch }

})
