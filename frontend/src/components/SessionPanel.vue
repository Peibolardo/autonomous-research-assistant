<script setup lang="ts">
import { ref } from 'vue'

import SessionTitleEditor from '@/components/SessionTitleEditor.vue'
import { formatDate } from '@/components/workspaceFormat'
import type SessionUpdate from '@/interfaces/SessionUpdate'
import type { SessionListItem } from '@/interfaces/Workspace'

withDefaults(defineProps<{
    sessions: SessionListItem[]
    renameSession: (sessionId: string, update: SessionUpdate) => Promise<void>
    activeSessionId?: string | null
    loading?: boolean
    locked?: boolean
    error?: string
}>(), { activeSessionId: null, error: '' })

const editingSessionId = ref<string | null>(null)

defineEmits<{
    select: [sessionId: string]
    'new-session': []
    retry: []
}>()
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

        <nav v-if="sessions.length" class="session-nav" aria-label="Research sessions">
            <template v-for="session in sessions" :key="session.id">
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
                :disabled="locked"
                @click="$event.detail < 2 && $emit('select', session.id)"
                @keydown.f2.prevent="editingSessionId = session.id"
            >
                <span class="session-title" @dblclick.stop="editingSessionId = session.id">{{ session.title }}</span>
                <time :datetime="session.updated_at">{{ formatDate(session.updated_at) }}</time>
            </button>
            </template>
        </nav>
    </aside>
</template>
