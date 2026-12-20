<script setup lang="ts">
import { toRefs } from 'vue'

import MarkdownContent from '@/components/MarkdownContent.vue'
import { formatArtifactName } from '@/components/workspaceFormat'
import { useArtifactPreview } from '@/composables/useArtifactPreview'
import type { WorkspaceArtifact } from '@/interfaces/Workspace'

const props = withDefaults(defineProps<{
    artifacts: WorkspaceArtifact[]
    activeExecutionId?: string | null
    error?: string
}>(), { activeExecutionId: null, error: '' })

const { artifacts, activeExecutionId } = toRefs(props)
const {
    activeArtifact,
    content,
    error: previewError,
    loading,
    artifactKey,
    selectArtifact,
    clearSelection,
    loadContent,
    getArtifactUrl,
} = useArtifactPreview(artifacts, activeExecutionId)
</script>

<template>
    <aside class="artifact-panel" aria-labelledby="artifacts-heading">
        <div class="section-heading">
            <h2 id="artifacts-heading">
                <button
                    type="button"
                    class="disclosure-toggle report-dismiss"
                    :aria-expanded="!!activeArtifact"
                    :aria-disabled="!activeArtifact"
                    aria-controls="report-preview"
                    @click="clearSelection"
                >Research reports</button>
            </h2>
            <span v-if="artifacts.length" class="report-count" :aria-label="`${artifacts.length} reports`">
                {{ artifacts.length }}
            </span>
        </div>

        <p v-if="error" class="notice notice-error" role="alert">{{ error }}</p>

        <div v-if="!artifacts.length" class="artifact-empty">
            <p>Generated reports will appear here.</p>
            <p class="muted">Ask the agent to create a Markdown report if you want to keep its findings and sources together.</p>
        </div>

        <template v-else>
            <nav class="artifact-list" aria-label="Generated reports">
                <button
                    v-for="(artifact, index) in artifacts"
                    :key="artifactKey(artifact)"
                    type="button"
                    class="artifact-link"
                    :class="{ 'is-selected': activeArtifact && artifactKey(activeArtifact) === artifactKey(artifact) }"
                    :aria-pressed="!!activeArtifact && artifactKey(activeArtifact) === artifactKey(artifact)"
                    :title="artifact.filename"
                    @click="selectArtifact(artifact)"
                >
                    {{ formatArtifactName(artifact, index) }}
                </button>
            </nav>

            <div v-if="activeArtifact" id="report-preview" class="report" :aria-busy="loading">
                <div class="report-body" tabindex="0">
                    <p v-if="loading" class="muted" role="status">Loading report…</p>
                    <div v-else-if="previewError" class="notice notice-error" role="alert">
                        <p>{{ previewError }}</p>
                        <button type="button" class="text-button" @click="loadContent">Retry</button>
                    </div>
                    <MarkdownContent v-else-if="content" :markdown="content" />
                    <p v-else-if="activeArtifact.id && activeArtifact.artifact_type !== 'markdown'" class="muted">
                        Preview is available for Markdown reports. You can download this file.
                    </p>
                    <p v-else-if="activeArtifact.id" class="muted">This report has no content.</p>
                    <p v-else class="muted">Available once the run finishes.</p>
                </div>
                <div v-if="activeArtifact.id" class="report-footer">
                    <a
                        class="button button-outline"
                        :href="getArtifactUrl(activeArtifact.id)"
                        :download="activeArtifact.filename"
                    >
                        Download report <span aria-hidden="true">↓</span>
                    </a>
                </div>
            </div>
        </template>
    </aside>
</template>
