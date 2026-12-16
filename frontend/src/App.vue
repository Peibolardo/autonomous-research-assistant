<script setup lang="ts">
import ResearchWorkspace from '@/components/ResearchWorkspace.vue'
import { useColorTheme } from '@/composables/useColorTheme'

const { theme, toggleTheme } = useColorTheme()
</script>

<template>
    <header class="masthead">
        <a class="brand" href="./" aria-label="Autonomous Research Assistant home">
            <span class="brand-mark" aria-hidden="true">A</span>
            <span>Autonomous Research Assistant</span>
        </a>
        <div class="masthead-actions">
            <span class="masthead-label">Research workspace</span>
            <button type="button" class="button button-outline theme-toggle" @click="toggleTheme">
                {{ theme === 'dark' ? 'Light mode' : 'Dark mode' }}
            </button>
        </div>
    </header>

    <ResearchWorkspace />
</template>
