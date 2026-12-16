<script setup lang="ts">
import { computed } from 'vue'

import ArtifactPanel from '@/components/ArtifactPanel.vue'
import ExecutionPanel from '@/components/ExecutionPanel.vue'
import SessionPanel from '@/components/SessionPanel.vue'
import { useResearchWorkspace } from '@/composables/useResearchWorkspace'

const {
    activeSession,
    activeSessionId,
    activeExecutionId,
    sessions,
    executions,
    artifacts,
    currentRun,
    draft,
    loadingSessions,
    loadingHistory,
    loadingExecution,
    running,
    sessionError,
    historyError,
    runError,
    artifactError,
    loadSessions,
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
    <main class="workspace">
        <SessionPanel
            :sessions="sessions"
            :active-session-id="activeSessionId"
            :loading="loadingSessions"
            :locked="running"
            :error="sessionError"
            @select="selectSession"
            @new-session="resetWorkspace()"
            @retry="loadSessions"
        />

        <ExecutionPanel
            v-model:draft="draft"
            :session="activeSession"
            :executions="executions"
            :active-execution-id="activeExecutionId"
            :run="currentRun"
            :artifacts="runArtifacts"
            :loading-history="loadingHistory"
            :loading-run="loadingExecution"
            :running="running"
            :history-error="historyError"
            :run-error="runError"
            @select="selectExecution"
            @submit="submitResearch"
            @stop="stopResearch"
        />

        <ArtifactPanel
            :artifacts="artifacts"
            :active-execution-id="activeExecutionId"
            :error="artifactError"
        />
    </main>
</template>
