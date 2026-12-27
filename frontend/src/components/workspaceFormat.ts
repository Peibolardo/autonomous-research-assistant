import type Artifact from '@/interfaces/Artifact'

const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })
const dateTimeFormat = new Intl.DateTimeFormat(undefined, {
    month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
})
const numberFormat = new Intl.NumberFormat()

export function formatDate(value: string | null | undefined, withTime: boolean = false): string {
    return value ? (withTime ? dateTimeFormat : dateFormat).format(new Date(value)) : ''
}

export function formatDuration(seconds: number | null | undefined): string {
    if (seconds == null) return '—'
    if (seconds < 1) return `${Math.round(seconds * 1000)} ms`
    if (seconds < 60) return `${seconds.toFixed(1)} s`
    const total = Math.round(seconds)
    return `${Math.floor(total / 60)}m ${total % 60}s`
}

export function formatNumber(value: number | null | undefined): string {
    return value == null ? '—' : numberFormat.format(value)
}

export function formatArtifactName(artifact: Artifact, index: number): string {
    const generatedName = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.md$/i
    return generatedName.test(artifact.filename) ? `Report ${index + 1}` : artifact.filename
}

/**
 * Display known integrations with their brand names while preserving server identifiers.
 */
export function formatIntegrationName(name: string): string {
    if (name === 'github') return 'GitHub'
    if (name === 'ara') return 'ARA'
    return name
}

export function formatLabel(value: string | null | undefined): string {
    if (!value) return ''
    const label = value.replaceAll('_', ' ')
    return label[0].toUpperCase() + label.slice(1)
}
