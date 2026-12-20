<script setup lang="ts">
import { computed } from 'vue'

import { formatArtifactName, formatDuration, formatLabel, formatNumber } from '@/components/workspaceFormat'
import type { RunArtifact, TimelineStep } from '@/interfaces/Workspace'

const props = defineProps<{
    operations: Record<string, TimelineStep>
    iterations: number[]
    artifacts: RunArtifact[]
    waiting?: boolean
}>()

const stepNames = {
    llm_invocation: 'Model invocation',
    context_compression: 'Context compression',
    synthesis: 'Final synthesis',
    evaluation: 'Artifact evaluation',
    tool_execution: 'Tool execution',
}

const operationArtifacts = computed(() => {
    const groups = new Map<string, RunArtifact[]>()
    for (const artifact of props.artifacts) {
        if (!artifact.operationId) continue
        const reports = groups.get(artifact.operationId) ?? []
        reports.push(artifact)
        groups.set(artifact.operationId, reports)
    }
    return groups
})
const unlinkedArtifacts = computed(() => props.artifacts.filter(
    artifact => !artifact.operationId || !props.operations[artifact.operationId],
))

const groups = computed(() => {
    const iterations = new Map<number, TimelineStep[]>(props.iterations.map(iteration => [iteration, []]))
    const steps = Object.values(props.operations).sort((left, right) => left.sequence - right.sequence)

    for (const step of steps) {
        const group = iterations.get(step.iteration) ?? []
        group.push(step)
        iterations.set(step.iteration, group)
    }

    return [...iterations].sort(([left], [right]) => left - right)
})
</script>

<template>
    <details class="timeline" open>
        <summary class="disclosure-toggle"><h2>Execution timeline</h2></summary>
        <p v-if="!groups.length" class="empty-note">
            {{ waiting ? 'Waiting for the first operation…' : 'No operations were recorded for this execution.' }}
        </p>

        <section v-for="[iteration, steps] in groups" :key="iteration" class="iteration">
            <h3>Iteration {{ iteration }}</h3>
            <p v-if="!steps.length" class="muted">Waiting for operations…</p>
            <ol v-else class="step-list">
                <li v-for="step in steps" :key="step.step_id" class="step-item">
                    <span class="step-indicator" :class="`step-${step.status}`" aria-hidden="true"></span>
                    <div class="step-main">
                        <strong>{{ step.tool_name ? formatLabel(step.tool_name) : stepNames[step.step_type] }}</strong>
                        <small v-if="step.error_code" class="step-error">{{ formatLabel(step.error_code) }}</small>
                        <small v-else-if="step.reduced_context_tokens != null" class="muted">
                            {{ formatNumber(step.reduced_context_tokens) }} context tokens removed
                        </small>
                        <small
                            v-if="step.token_usage && (step.step_type === 'evaluation' || (!step.error_code && step.reduced_context_tokens == null))"
                            class="muted"
                        >{{ formatNumber(step.token_usage.total_tokens) }} tokens</small>
                        <template v-if="step.evaluation_result">
                            <div class="evaluation-verdict">
                                <span class="status" :class="step.evaluation_result.passed ? 'status-completed' : 'status-partial'">
                                    {{ step.evaluation_result.passed ? 'Passed' : 'Rejected' }}
                                </span>
                                <small class="muted">Score {{ formatNumber(step.evaluation_result.score) }}/10</small>
                            </div>
                            <details
                                v-if="step.evaluation_result.feedback || step.evaluation_result.missing_requirements.length || step.evaluation_result.unsupported_claims.length"
                                class="evaluation-feedback"
                            >
                                <summary>Evaluation feedback</summary>
                                <p v-if="step.evaluation_result.feedback">{{ step.evaluation_result.feedback }}</p>
                                <div v-if="step.evaluation_result.missing_requirements.length">
                                    <strong>Missing requirements</strong>
                                    <ul>
                                        <li v-for="(item, index) in step.evaluation_result.missing_requirements" :key="index">{{ item }}</li>
                                    </ul>
                                </div>
                                <div v-if="step.evaluation_result.unsupported_claims.length">
                                    <strong>Unsupported claims</strong>
                                    <ul>
                                        <li v-for="(item, index) in step.evaluation_result.unsupported_claims" :key="index">{{ item }}</li>
                                    </ul>
                                </div>
                            </details>
                        </template>
                        <small
                            v-for="artifact in operationArtifacts.get(step.step_id)"
                            :key="artifact.file_path"
                            class="generated-report"
                        >Report generated · {{ formatArtifactName(artifact, artifact.reportIndex) }}</small>
                    </div>
                    <span class="status" :class="`status-${step.status}`">{{ formatLabel(step.status) }}</span>
                    <span class="step-time">{{ formatDuration(step.execution_time) }}</span>
                </li>
            </ol>
        </section>
        <ul v-if="unlinkedArtifacts.length" class="report-events" aria-label="Generated reports">
            <li v-for="artifact in unlinkedArtifacts" :key="artifact.file_path">
                Report generated · {{ formatArtifactName(artifact, artifact.reportIndex) }}
            </li>
        </ul>
    </details>
</template>
