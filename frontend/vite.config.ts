import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vitest/config'
import { loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '..', '')
  return {
    envDir: '..',
    define: {
      global: 'globalThis',
    },
    plugins: [react(), tailwindcss()],
    server: {
      proxy: {
        '/api': {
          target: env.INSIGHTAI_API_PROXY ?? 'http://localhost:8001',
          changeOrigin: true,
        },
      },
    },
    test: {
      environment: 'jsdom',
      setupFiles: './src/test-setup.ts',
      globals: true,
      css: true,
    },
  }
})
