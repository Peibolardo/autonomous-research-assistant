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
const input = ref<HTMLTextAreaElement | null>(null)
const saving = ref(false)
const error = ref('')

onMounted(() => {
    input.value?.focus()
    input.value?.setSelectionRange(title.value.length, title.value.length)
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

    const value = title.value.replace(/[\r\n]+/g, ' ').trim()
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

/**
 * Save on Enter while letting the input method finish composing text first.
 */
function saveOnEnter(event: KeyboardEvent): void {
    if (event.isComposing) return
    event.preventDefault()
    void submitTitle()
}
</script>

<template>
    <form
        class="session-title-editor"
        @submit.prevent="submitTitle"
        @keydown.esc.prevent="cancelEditing"
    >
        <textarea
            ref="input"
            v-model="title"
            class="session-title"
            rows="1"
            maxlength="255"
            aria-label="Session title"
            :aria-invalid="!!error"
            :readonly="saving"
            @keydown.enter="saveOnEnter"
            @blur="cancelEditing"
        ></textarea>
        <slot />
        <p v-if="error" class="notice notice-error" role="alert">{{ error }}</p>
    </form>
</template>
