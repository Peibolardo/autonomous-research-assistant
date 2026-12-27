<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'

import IntegrationName from '@/components/IntegrationName.vue'
import { formatLabel } from '@/components/workspaceFormat'
import type { IntegrationFeedback } from '@/composables/useMcpIntegrations'
import type { McpRemoteTool, McpServer } from '@/interfaces/McpIntegration'

const props = defineProps<{
    server: McpServer
    feedback?: IntegrationFeedback
    loading: boolean
    tools?: McpRemoteTool[]
    saveCredential: (name: string, token: string) => Promise<boolean>
    inspectTools: (name: string) => Promise<boolean>
}>()
const emit = defineEmits<{
    close: []
    test: [name: string]
}>()
const dialog = ref<HTMLDialogElement | null>(null)
const credentialButton = ref<HTMLButtonElement | null>(null)
const tokenInput = ref<HTMLInputElement | null>(null)
const editingCredential = ref(false)
const token = ref('')
const toolsExpanded = ref(false)
let pressedBackdrop = false

onMounted(() => dialog.value?.showModal())

/**
 * Fall back to backdrop hit testing when the browser lacks native dialog light dismissal.
 */
function isBackdrop(event: MouseEvent): boolean {
    if (!dialog.value || 'closedBy' in HTMLDialogElement.prototype || event.target !== dialog.value) return false
    const { left, right, top, bottom } = dialog.value.getBoundingClientRect()
    return event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom
}

function handleBackdropClick(event: MouseEvent): void {
    if (pressedBackdrop && isBackdrop(event)) dialog.value?.close()
    pressedBackdrop = false
}

async function openCredentialForm(): Promise<void> {
    editingCredential.value = true
    await nextTick()
    tokenInput.value?.focus()
}

async function hideCredentialForm(): Promise<void> {
    token.value = ''
    editingCredential.value = false
    await nextTick()
    if (dialog.value?.open) credentialButton.value?.focus()
}

/**
 * Clear the write-only value immediately. Keep the form open with an empty field if saving fails.
 */
async function submitCredential(): Promise<void> {
    if (!token.value || props.loading || props.feedback?.pending) return
    const submitted = token.value
    token.value = ''
    if (await props.saveCredential(props.server.name, submitted)) await hideCredentialForm()
}

/**
 * Keep expansion local so a reopened dialog starts closed even when tools were already loaded.
 */
async function toggleTools(): Promise<void> {
    if (toolsExpanded.value) {
        toolsExpanded.value = false
        return
    }
    toolsExpanded.value = await props.inspectTools(props.server.name)
}

function closeDialog(): void {
    token.value = ''
    editingCredential.value = false
    toolsExpanded.value = false
    emit('close')
}
</script>

<template>
    <Teleport to="body">
        <dialog
            ref="dialog"
            class="workspace-dialog integration-dialog"
            aria-labelledby="integration-title"
            closedby="any"
            @pointerdown="pressedBackdrop = isBackdrop($event)"
            @pointercancel="pressedBackdrop = false"
            @click.self="handleBackdropClick"
            @close="closeDialog"
        >
            <div class="workspace-dialog-content">
                <h2 id="integration-title" class="integration-title">
                    <IntegrationName :name="server.name" />
                    <span>settings</span>
                </h2>
                <p class="muted">{{ server.description }}</p>
                <p class="muted integration-url">{{ server.url }}</p>
                <p class="muted">
                    {{ server.enabled ? 'Enabled' : 'Disabled' }} · {{ server.available ? 'Available' : 'Unavailable' }} ·
                    {{ server.has_credentials ? 'Credential configured' : 'No credential configured' }}
                </p>

                <form v-if="editingCredential" class="integration-credential" @submit.prevent="submitCredential">
                    <label for="integration-token">{{ server.has_credentials ? 'Replacement token' : 'Authentication token' }}</label>
                    <input
                        id="integration-token"
                        ref="tokenInput"
                        v-model="token"
                        type="password"
                        autocomplete="off"
                        maxlength="4096"
                        required
                        :disabled="loading || !!feedback?.pending"
                    >
                    <div class="integration-dialog-actions">
                        <button class="button button-outline" type="submit" :disabled="!token || loading || !!feedback?.pending">
                            Save credential
                        </button>
                        <button class="button button-outline" type="button" :disabled="feedback?.pending === 'credential'" @click="hideCredentialForm">
                            Cancel
                        </button>
                    </div>
                </form>
                <div v-else-if="server.requires_auth || server.has_credentials" class="integration-dialog-actions">
                    <button
                        ref="credentialButton"
                        class="button button-outline"
                        type="button"
                        :disabled="loading || !!feedback?.pending"
                        @click="openCredentialForm"
                    >{{ server.has_credentials ? 'Replace token' : 'Configure token' }}</button>
                </div>

                <div class="integration-dialog-actions">
                    <button
                        class="button button-outline"
                        type="button"
                        :disabled="!server.available || loading || !!feedback?.pending"
                        @click="$emit('test', server.name)"
                    >Test connection</button>
                    <button
                        class="button button-outline"
                        type="button"
                        :disabled="!toolsExpanded && (!server.available || loading || !!feedback?.pending)"
                        :aria-expanded="toolsExpanded"
                        :aria-controls="toolsExpanded ? 'integration-tools' : undefined"
                        @click="toggleTools"
                    >{{ toolsExpanded ? 'Hide tools' : 'Inspect tools' }}</button>
                </div>
                <p v-if="!server.available" class="muted">Enable the integration and configure any required credential to use these actions.</p>
                <p v-if="feedback?.pending" class="muted" role="status">
                    {{ feedback.pending === 'connection' ? 'Testing connection…' : feedback.pending === 'tools' ? 'Loading tools…' : 'Saving changes…' }}
                </p>
                <p v-if="feedback?.message" class="muted" role="status">{{ feedback.message }}</p>
                <p v-if="feedback?.error" class="notice notice-error" role="alert">{{ feedback.error }}</p>
                <div v-if="toolsExpanded && tools" id="integration-tools" class="integration-tools">
                    <h3>Remote tools</h3>
                    <p v-if="!tools.length" class="muted">The server returned no tools.</p>
                    <ul v-else>
                        <li v-for="tool in tools" :key="tool.name">
                            <strong>{{ formatLabel(tool.name) }}</strong>
                            <p v-if="tool.description" class="muted">{{ tool.description }}</p>
                        </li>
                    </ul>
                </div>
                <div class="workspace-dialog-actions">
                    <button class="button button-outline" type="button" autofocus @click="dialog?.close()">Close</button>
                </div>
            </div>
        </dialog>
    </Teleport>
</template>
