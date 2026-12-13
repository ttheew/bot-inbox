import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// The built console goes into the Python package, where FastAPI serves it.
// In development, `npm run dev` proxies /api and /mcp to the server on port 8787.
export default defineConfig({
  plugins: [vue()],
  build: { outDir: '../bot_inbox/static', emptyOutDir: true, assetsInlineLimit: 0 },
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8787', '/mcp': 'http://127.0.0.1:8787', '/health': 'http://127.0.0.1:8787' },
  },
})
