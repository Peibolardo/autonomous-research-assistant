import { computed, ref, watch } from 'vue'
import type { Ref } from 'vue'

import type { WorkspaceArtifact } from '@/interfaces/Workspace'
import { useArtifactStore } from '@/stores/artifactStore'

export function useArtifactPreview(artifacts: Ref<WorkspaceArtifact[]>, activeExecutionId: Ref<string | null>) {

    const artifactStore = useArtifactStore()
    const activeKey = ref<string | null>(null)
    const content = ref('')
    const error = ref('')
    const loading = ref(false)
    let previewRequest = 0

    /**
     * Match a live artifact to the same artifact once the backend assigns its ID.
     */
    function artifactKey(artifact: WorkspaceArtifact): string {
        return `${artifact.executionId}:${artifact.file_path}`
    }

    const activeArtifact = computed(() => artifacts.value.find(
        artifact => artifactKey(artifact) === activeKey.value,
    ))

    /**
     * Toggle the report preview without hiding the list of available reports.
     */
    function selectArtifact(artifact: WorkspaceArtifact): void {
        const key = artifactKey(artifact)
        activeKey.value = activeKey.value === key ? null : key
    }

    /**
     * Clear the preview when it is dismissed or the active execution changes.
     */
    function clearSelection(): void {
        activeKey.value = null
    }

    /**
     * Load the chosen Markdown without displaying a response from an earlier selection.
     */
    async function loadContent(): Promise<void> {
        const requestId = ++previewRequest
        const artifact = activeArtifact.value
        content.value = ''
        error.value = ''
        loading.value = false

        if (!artifact?.id || artifact.artifact_type !== 'markdown') return
        loading.value = true

        try {
            const markdown = await artifactStore.getArtifactContent(artifact.id)
            if (requestId === previewRequest) content.value = markdown
        } catch (failure) {
            if (requestId === previewRequest) error.value = failure instanceof Error ? failure.message : String(failure)
        } finally {
            if (requestId === previewRequest) loading.value = false
        }
    }

    watch(activeExecutionId, clearSelection)
    watch([activeKey, () => activeArtifact.value?.id], loadContent)

    return {
        activeArtifact,
        content,
        error,
        loading,
        artifactKey,
        selectArtifact,
        clearSelection,
        loadContent,
        getArtifactUrl: artifactStore.getArtifactUrl,
    }

}
