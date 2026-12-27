import { defineStore } from 'pinia'
import { ref } from 'vue'

import { apiUrl, request, requestJson } from '@/api/http'
import type { McpConnectionTest, McpRemoteTool, McpServer } from '@/interfaces/McpIntegration'

export const useMcpIntegrationStore = defineStore('mcp-integrations', () => {

    const servers = ref<McpServer[]>([])
    const loaded = ref(false)
    const loading = ref(false)
    const error = ref('')

    /**
     * Cache the catalog for this workspace. An explicit refresh also serves as a retry.
     */
    async function loadServers(refresh = false): Promise<void> {
        if (loading.value || (!refresh && (loaded.value || error.value))) return
        loading.value = true
        error.value = ''
        try {
            servers.value = await requestJson<McpServer[]>('/mcp-servers')
            loaded.value = true
        } catch (failure) {
            error.value = failure instanceof Error ? failure.message : 'Integrations could not be loaded.'
        } finally {
            loading.value = false
        }
    }

    function updateServer(updated: McpServer): void {
        servers.value = servers.value.map(server => server.name === updated.name ? updated : server)
    }

    /**
     * Save the global enabled state and return the updated integration.
     */
    async function updateEnabled(name: string, enabled: boolean): Promise<McpServer> {
        const response = await request(`/mcp-servers/${encodeURIComponent(name)}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled }),
        })
        const updated = await response.json() as McpServer
        updateServer(updated)
        return updated
    }

    /**
     * Submit the write-only token and show a fixed error if the request fails.
     */
    async function saveCredential(name: string, token: string): Promise<McpServer> {
        try {
            const response = await fetch(apiUrl(`/mcp-servers/${encodeURIComponent(name)}/credentials`), {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ token }),
            })
            if (!response.ok) throw new Error()
            const updated = await response.json() as McpServer
            updateServer(updated)
            return updated
        } catch {
            throw new Error('The credential could not be saved. Check it and try again.')
        }
    }

    /**
     * Ask the server to test connectivity by listing tools.
     */
    async function testConnection(name: string): Promise<McpConnectionTest> {
        const response = await request(`/mcp-servers/${encodeURIComponent(name)}/test`, { method: 'POST' })
        return response.json() as Promise<McpConnectionTest>
    }

    /**
     * Retrieve remote tool metadata for inspection.
     */
    async function getTools(name: string): Promise<McpRemoteTool[]> {
        return requestJson<McpRemoteTool[]>(`/mcp-servers/${encodeURIComponent(name)}/tools`)
    }

    return { servers, loaded, loading, error, loadServers, updateEnabled, saveCredential, testConnection, getTools }

})
