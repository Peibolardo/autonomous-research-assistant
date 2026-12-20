import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

type ColorTheme = 'light' | 'dark'

const preferenceKey = 'ara-color-theme'

export function useColorTheme() {

    const deviceTheme = window.matchMedia('(prefers-color-scheme: dark)')
    const followsDark = ref(deviceTheme.matches)
    const preference = ref<ColorTheme | null>(readPreference())
    const theme = computed<ColorTheme>(() => preference.value ?? (followsDark.value ? 'dark' : 'light'))

    /**
     * Restore the saved choice, or follow the device when storage is unavailable.
     */
    function readPreference(): ColorTheme | null {
        try {
            const saved = window.localStorage.getItem(preferenceKey)
            return saved === 'light' || saved === 'dark' ? saved : null
        } catch {
            return null
        }
    }

    /**
     * Remember the explicit choice for future visits.
     */
    function toggleTheme(): void {
        const next = theme.value === 'dark' ? 'light' : 'dark'
        preference.value = next

        try {
            window.localStorage.setItem(preferenceKey, next)
        } catch {
            // The theme can still change for this visit when storage is blocked.
        }
    }

    /**
     * Keep the default theme in sync with device changes.
     */
    function updateDeviceTheme(event: MediaQueryListEvent): void {
        followsDark.value = event.matches
    }

    watch(theme, value => {
        const root = document.documentElement
        root.dataset.theme = value
        document.querySelector('meta[name="theme-color"]')?.setAttribute(
            'content', getComputedStyle(root).backgroundColor,
        )
    }, { immediate: true })

    onMounted(() => deviceTheme.addEventListener('change', updateDeviceTheme))
    onUnmounted(() => deviceTheme.removeEventListener('change', updateDeviceTheme))

    return { theme, toggleTheme }

}
