<script setup lang="ts">
import ExecutionTimeline from '@/components/ExecutionTimeline.vue'
import MarkdownContent from '@/components/MarkdownContent.vue'
import { formatDate, formatDuration, formatLabel, formatNumber } from '@/components/workspaceFormat'
import type AgentExecution from '@/interfaces/AgentExecution'
import type { RunArtifact, SessionListItem, WorkspaceRun } from '@/interfaces/Workspace'

withDefaults(defineProps<{
    session?: SessionListItem | null
    executions: AgentExecution[]
    activeExecutionId?: string | null
    run?: WorkspaceRun | null
    artifacts: RunArtifact[]
    loadingHistory?: boolean
    loadingRun?: boolean
    running?: boolean
    historyError?: string
    runError?: string
}>(), { session: null, activeExecutionId: null, run: null, historyError: '', runError: '' })

const draft = defineModel<string>('draft', { required: true })
defineEmits<{
    select: [execution: AgentExecution]
    submit: []
    stop: []
}>()
</script>

<template>
    <section class="execution-panel" aria-labelledby="research-heading">
        <div class="execution-scroll">
            <div class="research-heading">
                <h1 id="research-heading">{{ session?.title || 'New research' }}</h1>
                <span v-if="running && run?.status === 'running'" class="status status-running" role="status">
                    In progress
                </span>
            </div>

            <div v-if="executions.length || loadingHistory || historyError" class="history-section">
                <h2>Execution history</h2>
                <p v-if="loadingHistory" class="muted" role="status">Loading executions…</p>
                <p v-if="historyError" class="notice notice-error" role="alert">{{ historyError }}</p>
                <div v-if="executions.length" class="execution-index" aria-label="Past research requests">
                    <button
                        v-for="execution in executions"
                        :key="execution.id"
                        type="button"
                        class="execution-link"
                        :class="{ 'is-selected': activeExecutionId === execution.id }"
                        :aria-pressed="activeExecutionId === execution.id"
                        :disabled="running"
                        @click="$emit('select', execution)"
                    >
                        <strong>{{ execution.request_message }}</strong>
                        <span class="muted">{{ formatDate(execution.created_at, true) }}</span>
                        <span class="status" :class="`status-${execution.status}`">{{ formatLabel(execution.status) }}</span>
                    </button>
                </div>
            </div>

            <div v-if="run" class="run-details" :aria-busy="loadingRun">
                <div class="request-details">
                    <div class="section-heading">
                        <h2>Research request</h2>
                        <span class="status" :class="`status-${run.status}`">{{ formatLabel(run.status) }}</span>
                    </div>
                    <p class="request-text">{{ run.request_message }}</p>
                    <p v-if="run.termination_reason && run.termination_reason !== 'natural_completion'" class="muted">
                        {{ formatLabel(run.termination_reason) }}
                    </p>
                </div>

                <p v-if="runError" class="notice notice-error" role="alert">{{ runError }}</p>
                <p v-if="loadingRun" class="muted" role="status">Loading execution details…</p>

                <template v-else>
                    <ExecutionTimeline
                        :operations="run.operations"
                        :iterations="run.observedIterations"
                        :artifacts="artifacts"
                        :waiting="run.status === 'running'"
                    />

                    <section v-if="run.total_execution_time != null || run.token_usage" class="run-metrics" aria-label="Execution metrics">
                        <h2>Execution metrics</h2>
                        <dl class="metric-grid">
                            <div>
                                <dt>Duration</dt>
                                <dd>{{ formatDuration(run.total_execution_time) }}</dd>
                            </div>
                            <div>
                                <dt>Tokens</dt>
                                <dd>{{ formatNumber(run.token_usage?.total_tokens) }}</dd>
                            </div>
                            <div>
                                <dt>Iterations</dt>
                                <dd>{{ formatNumber(run.iterations) }}</dd>
                            </div>
                            <div>
                                <dt>Tool calls</dt>
                                <dd>{{ formatNumber(run.tool_calls_count) }}</dd>
                            </div>
                        </dl>
                        <details v-if="run.execution_times || run.token_usage" class="metric-details">
                            <summary>Metrics breakdown</summary>
                            <dl>
                                <div><dt>Model time</dt><dd>{{ formatDuration(run.execution_times?.llm_execution_time) }}</dd></div>
                                <div><dt>Tool time</dt><dd>{{ formatDuration(run.execution_times?.tools_execution_time) }}</dd></div>
                                <div><dt>Overhead</dt><dd>{{ formatDuration(run.execution_times?.overhead_execution_time) }}</dd></div>
                                <div><dt>Compressions</dt><dd>{{ formatNumber(run.context_compressions) }}</dd></div>
                                <div v-if="run.token_usage"><dt>Input tokens</dt><dd>{{ formatNumber(run.token_usage.input_tokens) }}</dd></div>
                                <div v-if="run.token_usage"><dt>Output tokens</dt><dd>{{ formatNumber(run.token_usage.output_tokens) }}</dd></div>
                            </dl>
                        </details>
                    </section>

                    <section v-if="run.final_response" class="final-answer" aria-labelledby="final-answer-heading">
                        <h2 id="final-answer-heading">Final response</h2>
                        <MarkdownContent :markdown="run.final_response" />
                    </section>
                </template>
            </div>

            <div v-else-if="!loadingHistory" class="research-empty">
                <h2>{{ session ? 'Continue the research' : 'Start a research session' }}</h2>
                <p>{{ session ? 'Send a follow-up to build on this session.' : 'Enter a question or describe what you want the agent to investigate.' }}</p>
            </div>
        </div>

        <form class="composer" @submit.prevent="$emit('submit')">
            <label for="research-request">Research request</label>
            <textarea
                id="research-request"
                v-model="draft"
                rows="3"
                placeholder="What would you like to investigate?"
                :disabled="running"
            ></textarea>
            <div class="composer-actions">
                <button
                    v-if="running && run?.status === 'running'"
                    type="button"
                    class="button button-outline"
                    @click="$emit('stop')"
                >
                    Stop streaming
                </button>
                <button v-else class="button button-primary" type="submit" :disabled="running || !draft.trim()">
                    Send research request <span aria-hidden="true">↗</span>
                </button>
            </div>
        </form>
    </section>
</template>
