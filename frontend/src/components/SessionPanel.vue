<script setup lang="ts">
import { formatDate } from '@/components/workspaceFormat'
import type { SessionListItem } from '@/interfaces/Workspace'

withDefaults(defineProps<{
    sessions: SessionListItem[]
    activeSessionId?: string | null
    loading?: boolean
    locked?: boolean
    error?: string
}>(), { activeSessionId: null, error: '' })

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
            <button
                v-for="session in sessions"
                :key="session.id"
                type="button"
                class="session-link"
                :class="{ 'is-selected': session.id === activeSessionId }"
                :aria-current="session.id === activeSessionId ? 'true' : undefined"
                :disabled="locked"
                @click="$emit('select', session.id)"
            >
                <span class="session-title">{{ session.title }}</span>
                <time :datetime="session.updated_at">{{ formatDate(session.updated_at) }}</time>
            </button>
        </nav>
    </aside>
</template>
