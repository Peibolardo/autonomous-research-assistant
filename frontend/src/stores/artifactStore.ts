import { defineStore } from 'pinia'

import { apiUrl, request, requestJson } from '@/api/http'
import type Artifact from '@/interfaces/Artifact'

export const useArtifactStore = defineStore('artifact', () => {

    /**
     * Retrieve artifact metadata for one execution.
     */
    async function getExecutionArtifacts(executionId: string): Promise<Artifact[]> {
        return requestJson<Artifact[]>(`/executions/${executionId}/artifacts`)
    }

    /**
     * Return the backend's download URL for a persisted artifact.
     */
    function getArtifactUrl(artifactId: string): string {
        return apiUrl(`/artifacts/${artifactId}/download`)
    }

    /**
     * Read Markdown from the same endpoint used for downloading.
     */
    async function getArtifactContent(artifactId: string): Promise<string> {
        return (await request(`/artifacts/${artifactId}/download`)).text()
    }

    return {
        getExecutionArtifacts,
        getArtifactUrl,
        getArtifactContent,
    }

})
