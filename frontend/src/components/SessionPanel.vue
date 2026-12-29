<script setup lang="ts">
import { ref } from 'vue'

import SessionTitleEditor from '@/components/SessionTitleEditor.vue'
import { formatDate } from '@/components/workspaceFormat'
import type SessionUpdate from '@/interfaces/SessionUpdate'
import type { SessionListItem } from '@/interfaces/Workspace'

withDefaults(defineProps<{
    sessions: SessionListItem[]
    renameSession: (sessionId: string, update: SessionUpdate) => Promise<void>
    pendingDeletes: ReadonlySet<string>
    activeSessionId?: string | null
    loading?: boolean
    locked?: boolean
    error?: string
    actionError?: string
}>(), { activeSessionId: null, error: '', actionError: '' })

const editingSessionId = ref<string | null>(null)
const openActionsId = ref<string | null>(null)
const deleteTarget = ref<SessionListItem | null>(null)
const deletionDialog = ref<HTMLDialogElement | null>(null)

const emit = defineEmits<{
    select: [sessionId: string]
    'new-session': []
    'delete-session': [sessionId: string]
    retry: []
}>()

function rename(sessionId: string): void {
    openActionsId.value = null
    editingSessionId.value = sessionId
}

/**
 * Close the action disclosure when keyboard or pointer focus leaves its group.
 */
function dismissActions(event: FocusEvent): void {
    if (event.currentTarget instanceof HTMLElement && event.relatedTarget instanceof Node
        && event.currentTarget.contains(event.relatedTarget)) return
    openActionsId.value = null
}

function confirmSession(session: SessionListItem): void {
    deleteTarget.value = session
    deletionDialog.value?.showModal()
    openActionsId.value = null
}

/**
 * Dismiss the confirmation while the request waits so live research remains visible.
 */
function deleteConfirmed(): void {
    const session = deleteTarget.value
    if (!session) return
    deletionDialog.value?.close()
    emit('delete-session', session.id)
}
</script>

<template>
    <aside class="session-panel" aria-labelledby="sessions-heading">
        <div class="session-header">
            <h2 id="sessions-heading">Sessions</h2>
            <button type="button" class="button button-outline" :disabled="locked" @click="$emit('new-session')">
                <span aria-hidden="true">+</span> New research
            </button>
        </div>

        <div v-if="error" class="notice notice-error" role="alert">
            <p>{{ error }}</p>
            <button type="button" class="text-button" @click="$emit('retry')">Retry</button>
        </div>
        <p v-else-if="loading && !sessions.length" class="muted" role="status">Loading sessions…</p>
        <p v-else-if="!sessions.length" class="empty-note">Your research sessions will appear here after the first run.</p>
        <p v-if="actionError" class="notice notice-error" role="alert">{{ actionError }}</p>

        <nav v-if="sessions.length" class="session-nav" aria-label="Research sessions">
            <template v-for="session in sessions" :key="session.id">
            <div class="session-entry">
                <div class="session-entry-row">
                    <SessionTitleEditor
                        v-if="editingSessionId === session.id"
                        class="session-link"
                        :class="{ 'is-selected': session.id === activeSessionId }"
                        :session="session"
                        :save-title="renameSession"
                        @close="editingSessionId = null"
                    >
                        <time :datetime="session.updated_at">{{ formatDate(session.updated_at) }}</time>
                    </SessionTitleEditor>
                    <button
                        v-else
                        type="button"
                        class="session-link"
                        :class="{ 'is-selected': session.id === activeSessionId }"
                        :aria-current="session.id === activeSessionId ? 'true' : undefined"
                        :disabled="locked || pendingDeletes.has(session.id)"
                        @click="$event.detail < 2 && $emit('select', session.id)"
                        @keydown.f2.prevent="rename(session.id)"
                    >
                        <span class="session-title" @dblclick.stop="rename(session.id)">{{ session.title }}</span>
                        <time :datetime="session.updated_at">{{ formatDate(session.updated_at) }}</time>
                    </button>
                    <div class="session-actions" @focusout="dismissActions" @keydown.esc.stop="openActionsId = null">
                        <button
                            type="button"
                            class="button button-outline session-actions-toggle"
                            :aria-label="`Actions for ${session.title}`"
                            :aria-expanded="openActionsId === session.id"
                            :disabled="pendingDeletes.has(session.id)"
                            @click="openActionsId = openActionsId === session.id ? null : session.id"
                        >⋯</button>
                        <div v-if="openActionsId === session.id" class="session-actions-list">
                            <button type="button" class="button button-outline" @click="rename(session.id)">Rename</button>
                            <button type="button" class="button button-outline" @click="confirmSession(session)">Delete</button>
                        </div>
                    </div>
                </div>
                <p v-if="pendingDeletes.has(session.id)" class="muted session-delete-status" role="status">Deleting session…</p>
            </div>
            </template>
        </nav>

        <Teleport to="body">
            <dialog ref="deletionDialog" class="workspace-dialog" aria-labelledby="delete-session-title" aria-describedby="delete-session-description" @close="deleteTarget = null">
                <div class="workspace-dialog-content">
                    <h2 id="delete-session-title">Delete research session?</h2>
                    <p id="delete-session-description">
                        “{{ deleteTarget?.title }}” and all its executions and reports will be deleted.
                    </p>
                    <p v-if="locked && deleteTarget?.id === activeSessionId" class="muted">
                        Deletion waits for the current research to finish. You can keep watching the stream while it waits.
                    </p>
                    <div class="workspace-dialog-actions">
                        <button type="button" class="button button-outline" autofocus @click="deletionDialog?.close()">Cancel</button>
                        <button type="button" class="button button-danger" @click="deleteConfirmed">Delete session</button>
                    </div>
                </div>
            </dialog>
        </Teleport>
    </aside>
</template>
