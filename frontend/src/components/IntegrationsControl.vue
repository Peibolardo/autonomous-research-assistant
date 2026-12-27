<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'

import IntegrationName from '@/components/IntegrationName.vue'
import IntegrationSettingsDialog from '@/components/IntegrationSettingsDialog.vue'
import { formatIntegrationName } from '@/components/workspaceFormat'
import { useMcpIntegrations } from '@/composables/useMcpIntegrations'

const {
    servers, loading, error, feedback, toolsByServer, actionPending,
    loadServers, updateEnabled, saveCredential, testConnection, inspectTools,
} = useMcpIntegrations()
const trigger = ref<HTMLButtonElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const opened = ref(false)
const selectedName = ref('')
const selectedServer = computed(() => servers.value.find(server => server.name === selectedName.value))

/**
 * Keep the top-layer popover attached to the composer and inside the viewport.
 */
function positionPanel(): void {
    if (!trigger.value || !panel.value) return
    const rect = trigger.value.getBoundingClientRect()
    const { clientWidth, clientHeight } = document.documentElement
    const width = Math.min(368, clientWidth - 24)
    const above = rect.top - 20
    const below = clientHeight - rect.bottom - 20
    const openUpwards = above >= 156 || above >= below

    panel.value.style.left = `${Math.max(12, Math.min(rect.right + 48, clientWidth - 12) - width)}px`
    panel.value.style.width = `${width}px`
    panel.value.style.top = openUpwards ? 'auto' : `${rect.bottom + 8}px`
    panel.value.style.bottom = openUpwards ? `${clientHeight - rect.top + 8}px` : 'auto'
    panel.value.style.maxHeight = `${Math.max(88, openUpwards ? above : below)}px`
}

function repositionIfOpen(): void {
    if (opened.value) positionPanel()
}

/**
 * Use the native popover's toggle event so Escape and outside dismissal update the button.
 */
function handleToggle(event: ToggleEvent): void {
    opened.value = event.newState === 'open'
    if (opened.value) void loadServers()
}

/**
 * Dismiss on an outside press even when the target does not produce a click.
 */
function dismissOnOutsidePress(event: PointerEvent): void {
    if (!event.isPrimary || event.button !== 0 || !panel.value?.matches(':popover-open')) return
    const path = event.composedPath()
    if (path.includes(panel.value) || (trigger.value && path.includes(trigger.value))) return
    panel.value.hidePopover()
}

function openSettings(name: string): void {
    panel.value?.hidePopover()
    selectedName.value = name
}

function closeSettings(): void {
    selectedName.value = ''
    trigger.value?.focus()
}

onMounted(() => {
    document.addEventListener('pointerdown', dismissOnOutsidePress, true)
    window.addEventListener('resize', repositionIfOpen)
    window.addEventListener('scroll', repositionIfOpen, true)
})
onUnmounted(() => {
    document.removeEventListener('pointerdown', dismissOnOutsidePress, true)
    window.removeEventListener('resize', repositionIfOpen)
    window.removeEventListener('scroll', repositionIfOpen, true)
})
</script>

<template>
    <div class="integrations-control">
        <button
            ref="trigger"
            type="button"
            class="button button-outline"
            popovertarget="research-integrations"
            :aria-expanded="opened"
            aria-controls="research-integrations"
        >Integrations</button>
        <section
            id="research-integrations"
            ref="panel"
            class="integrations-popover"
            popover="auto"
            aria-labelledby="integrations-heading"
            @beforetoggle="positionPanel"
            @toggle="handleToggle"
        >
            <div class="integrations-content">
                <div class="section-heading">
                    <h2 id="integrations-heading">Integrations</h2>
                    <button v-if="!error" class="text-button" type="button" :disabled="loading || actionPending" @click="loadServers(true)">Refresh</button>
                </div>
                <p class="muted">Changes apply to all research, including future tool calls in a running investigation.</p>
                <p v-if="loading" class="muted" role="status">Loading integrations…</p>
                <div v-if="error" class="notice notice-error" role="alert">
                    <p>{{ error }}</p>
                    <button class="text-button" type="button" :disabled="actionPending" @click="loadServers(true)">Retry</button>
                </div>
                <p v-else-if="!loading && !servers.length" class="muted">No integrations configured.</p>
                <ul v-if="servers.length" class="integrations-list">
                    <li v-for="server in servers" :key="server.name">
                        <div class="section-heading">
                            <h3><IntegrationName :name="server.name" /></h3>
                            <span class="status" :class="server.available ? 'status-completed' : ''">
                                {{ server.available ? 'Available' : 'Unavailable' }}
                            </span>
                        </div>
                        <p class="muted">
                            {{ server.enabled ? 'Enabled' : 'Disabled' }} ·
                            {{ server.requires_auth ? (server.has_credentials ? 'Credential configured' : 'Credential required') : 'No authentication required' }}
                        </p>
                        <div class="integration-row-actions">
                            <button
                                type="button"
                                class="button button-outline"
                                :aria-label="`${server.enabled ? 'Disable' : 'Enable'} ${formatIntegrationName(server.name)}`"
                                :disabled="loading || !!feedback[server.name]?.pending || (!server.enabled && server.requires_auth && !server.has_credentials)"
                                @click="updateEnabled(server)"
                            >{{ server.enabled ? 'Disable' : 'Enable' }}</button>
                            <button type="button" class="text-button" :aria-label="`${formatIntegrationName(server.name)} settings`" @click="openSettings(server.name)">Settings</button>
                        </div>
                        <p v-if="feedback[server.name]?.pending" class="muted" role="status">Updating integration…</p>
                        <p v-if="feedback[server.name]?.message" class="muted" role="status">{{ feedback[server.name]?.message }}</p>
                        <p v-if="feedback[server.name]?.error" class="notice notice-error" role="alert">{{ feedback[server.name]?.error }}</p>
                    </li>
                </ul>
            </div>
        </section>

        <IntegrationSettingsDialog
            v-if="selectedServer"
            :server="selectedServer"
            :feedback="feedback[selectedServer.name]"
            :loading="loading"
            :tools="toolsByServer[selectedServer.name]"
            @close="closeSettings"
            :save-credential="saveCredential"
            :inspect-tools="inspectTools"
            @test="testConnection"
        />
    </div>
</template>
