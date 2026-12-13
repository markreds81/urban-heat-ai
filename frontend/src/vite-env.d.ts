/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the backend read API (see README.md, "API del backend"). No trailing slash. */
  readonly VITE_UHAI_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
