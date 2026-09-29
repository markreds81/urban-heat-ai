/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the backend read API (see backend/README.md). No trailing slash. */
  readonly VITE_UHAI_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
