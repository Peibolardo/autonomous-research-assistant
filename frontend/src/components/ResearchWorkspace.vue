<script setup lang="ts">
import { computed } from 'vue'

import ArtifactPanel from '@/components/ArtifactPanel.vue'
import ExecutionPanel from '@/components/ExecutionPanel.vue'
import SessionPanel from '@/components/SessionPanel.vue'
import { useResearchWorkspace } from '@/composables/useResearchWorkspace'
import { useWorkspaceResize } from '@/composables/useWorkspaceResize'

const { workspace, widths, resizing, startResize, moveResize, stopResize, resizeWithKey } = useWorkspaceResize()

const {
    activeSession,
    activeSessionId,
    activeSessionDeleting,
    activeExecutionId,
    sessions,
    executions,
    artifacts,
    currentRun,
    evaluationMetrics,
    draft,
    loadingSessions,
    loadingHistory,
    loadingExecution,
    running,
    sessionError,
    sessionActionError,
    pendingSessionDeletes,
    historyError,
    runError,
    artifactError,
    loadSessions,
    renameSession,
    deleteSession,
    selectSession,
    selectExecution,
    resetWorkspace,
    submitResearch,
    stopResearch,
} = useResearchWorkspace()

const runArtifacts = computed(() => artifacts.value.flatMap((artifact, reportIndex) => (
    artifact.executionId === currentRun.value?.id ? [{ ...artifact, reportIndex }] : []
)))
</script>

<template>
    <main
        ref="workspace"
        class="workspace"
        :class="{ 'is-resizing': resizing }"
        :style="{ '--sessions-width': widths.sessions + 'px', '--reports-width': widths.reports + 'px' }"
        @pointermove="moveResize"
        @lostpointercapture="stopResize"
    >
        <SessionPanel
            id="workspace-sessions"
            :sessions="sessions"
            :rename-session="renameSession"
            :active-session-id="activeSessionId"
            :loading="loadingSessions"
            :locked="running"
            :error="sessionError"
            :action-error="sessionActionError"
            :pending-deletes="pendingSessionDeletes"
            @delete-session="deleteSession"
            @select="selectSession"
            @new-session="resetWorkspace()"
            @retry="loadSessions"
        />

        <div
            class="panel-divider sessions-divider"
            role="separator"
            aria-label="Resize sessions panel"
            aria-orientation="vertical"
            aria-controls="workspace-sessions"
            :aria-valuemin="widths.minSessions"
            :aria-valuemax="widths.maxSessions"
            :aria-valuenow="widths.sessions"
            tabindex="0"
            @pointerdown="startResize('sessions', $event)"
            @keydown="resizeWithKey('sessions', $event)"
        ></div>

        <ExecutionPanel
            v-model:draft="draft"
            :session="activeSession"
            :executions="executions"
            :active-execution-id="activeExecutionId"
            :run="currentRun"
            :evaluation-metrics="evaluationMetrics"
            :artifacts="runArtifacts"
            :loading-history="loadingHistory"
            :loading-run="loadingExecution"
            :running="running"
            :session-deleting="activeSessionDeleting"
            :history-error="historyError"
            :run-error="runError"
            @select="selectExecution"
            @submit="submitResearch"
            @stop="stopResearch"
        />

        <div
            class="panel-divider reports-divider"
            role="separator"
            aria-label="Resize research reports panel"
            aria-orientation="vertical"
            aria-controls="workspace-reports"
            :aria-valuemin="widths.minReports"
            :aria-valuemax="widths.maxReports"
            :aria-valuenow="widths.reports"
            tabindex="0"
            @pointerdown="startResize('reports', $event)"
            @keydown="resizeWithKey('reports', $event)"
        ></div>

        <ArtifactPanel
            id="workspace-reports"
            :artifacts="artifacts"
            :active-execution-id="activeExecutionId"
            :error="artifactError"
        />
    </main>
</template>
