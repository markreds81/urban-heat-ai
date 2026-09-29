import { defineConfig } from 'vitest/config'

// Separate from vite.config.ts on purpose: this project's Vite config stays
// focused on building the app; only unit tests of pure logic run here
// (no jsdom/DOM environment needed, see src/**/*.test.ts).
export default defineConfig({
  test: {
    include: ['src/**/*.test.ts'],
  },
})
