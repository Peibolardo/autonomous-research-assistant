import { fileURLToPath, URL } from 'node:url'
import Vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
    const env = loadEnv(mode, process.cwd(), 'ARA_')
    const proxy = {
        '/api': {
            target: env.ARA_BACKEND_TARGET || 'http://127.0.0.1:8000',
            rewrite: (path: string): string => path.replace(/^\/api\b/, ''),
        },
    }

    return {
        plugins: [Vue()],
        resolve: {
            alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
        },
        server: { proxy },
        preview: { proxy },
    }
})
