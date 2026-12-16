<script setup>
import MarkdownIt from 'markdown-it'
import { computed } from 'vue'

const props = defineProps({ markdown: { type: String, required: true } })

// Model output can contain untrusted HTML, URLs and external images.
const renderer = new MarkdownIt({ html: false, linkify: true }).disable('image')
const renderedDocument = computed(() => renderer.render(props.markdown))
</script>

<template>
    <div class="markdown-content" v-html="renderedDocument"></div>
</template>
