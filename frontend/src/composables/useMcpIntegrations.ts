import { storeToRefs } from 'pinia'
import { computed, reactive } from 'vue'

import type { McpRemoteTool, McpServer } from '@/interfaces/McpIntegration'
import { useMcpIntegrationStore } from '@/stores/mcpIntegrationStore'

export interface IntegrationFeedback {
    pending?: 'enablement' | 'credential' | 'connection' | 'tools'
    message?: string
    error?: string
}

/**
 * Coordinate integration requests and keep status and feedback scoped to each server.
 */
export function useMcpIntegrations() {

    const store = useMcpIntegrationStore()
    const { servers, loaded, loading, error } = storeToRefs(store)
    const feedback = reactive<Record<string, IntegrationFeedback>>({})
    const toolsByServer = reactive<Partial<Record<string, McpRemoteTool[]>>>({})
    const actionPending = computed(() => Object.values(feedback).some(status => status.pending))

    /**
     * Refresh the catalog between writes so an earlier list response cannot overwrite a change.
     */
    async function loadServers(refresh = false): Promise<void> {
        if (!actionPending.value) await store.loadServers(refresh)
    }

    /**
     * Run one action per server and retain its outcome for the panel and settings dialog.
     */
    async function perform(
        name: string,
        action: NonNullable<IntegrationFeedback['pending']>,
        run: () => Promise<IntegrationFeedback>,
    ): Promise<boolean> {
        if (loading.value || feedback[name]?.pending) return false
        feedback[name] = { pending: action }
        try {
            feedback[name] = await run()
            return true
        } catch (failure) {
            feedback[name] = { error: failure instanceof Error ? failure.message : 'The integration request failed.' }
            return false
        }
    }

    /**
     * Display the persisted status returned by the backend after the change succeeds.
     */
    async function updateEnabled(server: McpServer): Promise<void> {
        await perform(server.name, 'enablement', async () => {
            const updated = await store.updateEnabled(server.name, !server.enabled)
            return { message: updated.enabled ? 'Integration enabled.' : 'Integration disabled.' }
        })
    }

    /**
     * Forward the submitted credential without retaining it in integration state.
     */
    async function saveCredential(name: string, token: string): Promise<boolean> {
        return perform(name, 'credential', async () => {
            await store.saveCredential(name, token)
            return { message: 'Credential saved.' }
        })
    }

    /**
     * Report connectivity separately from credential presence and availability.
     */
    async function testConnection(name: string): Promise<void> {
        await perform(name, 'connection', async () => {
            const result = await store.testConnection(name)
            return result.success
                ? { message: 'Connection test passed.' }
                : { error: 'The connection test did not succeed.' }
        })
    }

    /**
     * Load the available tools without running any.
     */
    async function inspectTools(name: string): Promise<boolean> {
        return perform(name, 'tools', async () => {
            toolsByServer[name] = await store.getTools(name)
            return {}
        })
    }

    return {
        servers, loaded, loading, error, feedback, toolsByServer, actionPending,
        loadServers, updateEnabled, saveCredential, testConnection, inspectTools,
    }

}
