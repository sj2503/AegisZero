/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Flask backend base URL used by the dev proxy. */
  readonly VITE_API_TARGET?: string
  /** '0' disables the built-in mock pipeline and connects to live SSE. */
  readonly VITE_USE_MOCK?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
