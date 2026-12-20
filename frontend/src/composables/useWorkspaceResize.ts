import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue'

type SidePanel = 'sessions' | 'reports'

interface PanelDrag {
    panel: SidePanel
    pointerId: number
    startX: number
    startWidth: number
}

const middleMinimum = 340
const mobileBreakpoint = 850

export function useWorkspaceResize() {

    const workspace = ref<HTMLElement | null>(null)
    const containerWidth = ref(0)
    const preferred = ref<Partial<Record<SidePanel, number>>>({})
    const drag = shallowRef<PanelDrag | null>(null)
    const resizing = computed(() => drag.value !== null)
    let observer: ResizeObserver | undefined

    const widths = computed(() => {
        const total = containerWidth.value
        const compact = total <= 1180
        const minSessions = compact ? 175 : 200
        const minReports = compact ? 235 : 290
        const maxLeft = total - middleMinimum - minReports
        const sessions = Math.max(minSessions, Math.min(
            Math.round(total * (preferred.value.sessions ?? (compact ? .18 : .175))), maxLeft,
        ))
        const maxReports = Math.max(minReports, total - middleMinimum - sessions)
        const reports = Math.max(minReports, Math.min(
            Math.round(total * (preferred.value.reports ?? (compact ? .29 : .285))), maxReports,
        ))

        return {
            sessions,
            reports,
            minSessions,
            minReports,
            maxSessions: Math.max(minSessions, total - middleMinimum - reports),
            maxReports,
        }
    })

    /**
     * Keep the center readable and store the preferred panel width as a share of the workspace.
     */
    function setWidth(panel: SidePanel, width: number): void {
        const { minSessions, minReports, maxSessions, maxReports } = widths.value
        const [min, max] = panel === 'sessions' ? [minSessions, maxSessions] : [minReports, maxReports]
        const other = panel === 'sessions' ? 'reports' : 'sessions'
        preferred.value[other] = widths.value[other] / containerWidth.value
        preferred.value[panel] = Math.max(min, Math.min(width, max)) / containerWidth.value
    }

    /**
     * Capture the pointer so dragging continues when it leaves the narrow divider.
     */
    function startResize(panel: SidePanel, event: PointerEvent): void {
        if (!event.isPrimary || event.button !== 0 || containerWidth.value <= mobileBreakpoint) return
        const divider = event.currentTarget
        if (!(divider instanceof HTMLElement)) return
        divider.focus()
        divider.setPointerCapture(event.pointerId)
        drag.value = { panel, pointerId: event.pointerId, startX: event.clientX, startWidth: widths.value[panel] }
        event.preventDefault()
    }

    /**
     * Move one divider while holding the width of the opposite panel.
     */
    function moveResize(event: PointerEvent): void {
        const active = drag.value
        if (!active || active.pointerId !== event.pointerId || containerWidth.value <= mobileBreakpoint) return
        const delta = event.clientX - active.startX
        setWidth(active.panel, active.startWidth + (active.panel === 'sessions' ? delta : -delta))
    }

    /**
     * End dragging when the browser releases pointer capture.
     */
    function stopResize(event: PointerEvent): void {
        if (drag.value?.pointerId === event.pointerId) drag.value = null
    }

    /**
     * Move the focused divider with the arrow keys or jump to its limits.
     */
    function resizeWithKey(panel: SidePanel, event: KeyboardEvent): void {
        if (containerWidth.value <= mobileBreakpoint) return
        let width = widths.value[panel]

        switch (event.key) {
            case 'ArrowLeft':
            case 'ArrowRight':
                width += (event.key === 'ArrowRight' ? 16 : -16) * (panel === 'sessions' ? 1 : -1)
                break
            case 'Home':
                width = panel === 'sessions' ? widths.value.minSessions : widths.value.minReports
                break
            case 'End':
                width = panel === 'sessions' ? widths.value.maxSessions : widths.value.maxReports
                break
            default:
                return
        }

        event.preventDefault()
        setWidth(panel, width)
    }

    onMounted(() => {
        if (!workspace.value) return
        containerWidth.value = workspace.value.clientWidth
        observer = new ResizeObserver(([entry]) => {
            if (entry) containerWidth.value = Math.floor(entry.contentRect.width)
        })
        observer.observe(workspace.value)
    })

    onUnmounted(() => observer?.disconnect())

    return { workspace, widths, resizing, startResize, moveResize, stopResize, resizeWithKey }

}
