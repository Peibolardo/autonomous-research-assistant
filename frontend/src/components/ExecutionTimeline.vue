<script setup>
import { computed } from 'vue'

import { formatArtifactName, formatDuration, formatLabel, formatNumber } from '@/components/workspaceFormat'

const props = defineProps({
    operations: { type: Object, required: true },
    iterations: { type: Array, required: true },
    artifacts: { type: Array, required: true },
    waiting: Boolean,
})

const stepNames = {
    llm_invocation: 'Model invocation',
    context_compression: 'Context compression',
    synthesis: 'Final synthesis',
    tool_execution: 'Tool execution',
}

const operationArtifacts = computed(() => {
    const groups = new Map()
    for (const artifact of props.artifacts) {
        if (!groups.has(artifact.operationId)) groups.set(artifact.operationId, [])
        groups.get(artifact.operationId).push(artifact)
    }
    return groups
})
const unlinkedArtifacts = computed(() => props.artifacts.filter(
    artifact => !artifact.operationId || !props.operations[artifact.operationId],
))

const groups = computed(() => {
    const iterations = new Map(props.iterations.map(iteration => [iteration, []]))
    const steps = Object.values(props.operations).sort((left, right) => left.sequence - right.sequence)

    for (const step of steps) {
        if (!iterations.has(step.iteration)) iterations.set(step.iteration, [])
        iterations.get(step.iteration).push(step)
    }

    return [...iterations].sort(([left], [right]) => left - right)
})
</script>

<template>
    <section class="timeline" aria-labelledby="timeline-heading">
        <h2 id="timeline-heading">Execution timeline</h2>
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
                        <small v-else-if="step.token_usage" class="muted">{{ formatNumber(step.token_usage.total_tokens) }} tokens</small>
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
    </section>
</template>
