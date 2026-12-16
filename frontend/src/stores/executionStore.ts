import { defineStore } from 'pinia'

import { requestJson } from '@/api/http'
import type AgentExecution from '@/interfaces/AgentExecution'
import type ExecutionStep from '@/interfaces/ExecutionStep'

export const useExecutionStore = defineStore('execution', () => {

    /**
     * Retrieve the stored run outcome and aggregate metrics.
     */
    async function getExecution(executionId: string): Promise<AgentExecution> {
        return requestJson<AgentExecution>(`/executions/${executionId}`)
    }

    /**
     * Retrieve the persisted steps for one execution.
     */
    async function getExecutionSteps(executionId: string): Promise<ExecutionStep[]> {
        return requestJson<ExecutionStep[]>(`/executions/${executionId}/steps`)
    }

    return { getExecution, getExecutionSteps }

})
