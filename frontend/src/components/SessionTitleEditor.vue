<script setup lang="ts">
import { onMounted, ref } from 'vue'

import type SessionUpdate from '@/interfaces/SessionUpdate'
import type { SessionListItem } from '@/interfaces/Workspace'

const props = defineProps<{
    session: SessionListItem
    saveTitle: (sessionId: string, update: SessionUpdate) => Promise<void>
}>()

const emit = defineEmits<{ close: [] }>()
const title = ref(props.session.title)
const input = ref<HTMLInputElement | null>(null)
const saving = ref(false)
const error = ref('')

onMounted(() => {
    input.value?.focus()
    input.value?.select()
})

/**
 * Discard the draft when the user presses Escape or leaves the editor.
 */
function cancelEditing(): void {
    if (!saving.value) emit('close')
}

/**
 * Save on Enter and keep the editor open if the server rejects the title.
 */
async function submitTitle(): Promise<void> {
    if (saving.value) return

    const value = title.value.trim()
    if (value === props.session.title) {
        emit('close')
        return
    }

    if (!value) {
        error.value = 'Enter a session title.'
        return
    }

    saving.value = true
    error.value = ''
    try {
        await props.saveTitle(props.session.id, { title: value })
        emit('close')
    } catch (failure) {
        error.value = failure instanceof Error ? failure.message : String(failure)
    } finally {
        saving.value = false
    }
}
</script>

<template>
    <form
        class="session-title-editor"
        @submit.prevent="submitTitle"
        @keydown.esc.prevent="cancelEditing"
    >
        <input
            ref="input"
            v-model="title"
            type="text"
            maxlength="255"
            aria-label="Session title"
            :aria-invalid="!!error"
            :readonly="saving"
            @blur="cancelEditing"
        >
        <p v-if="error" class="notice notice-error" role="alert">{{ error }}</p>
    </form>
</template>
