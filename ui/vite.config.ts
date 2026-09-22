import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath, URL } from 'node:url'

// The Flask backend (`backend/server`) owns both the REST surface and the SSE
// stream. We proxy in dev so the browser sees a same-origin app and we never
// deal with CORS or EventSource cross-origin credentials.
//
// NOTE: Flask's conventional port is 5000, but macOS binds 5000 to the AirPlay
// Receiver. Default to 5001 and let the backend override via VITE_API_TARGET.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const target = env.VITE_API_TARGET ?? 'http://127.0.0.1:5001'

  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: {
      port: 5173,
      strictPort: false,
      proxy: {
        '/api': { target, changeOrigin: true },
        // SSE: buffering must stay off or the perimeter never flips live.
        '/events': { target, changeOrigin: true, ws: false },
      },
    },
  }
})
