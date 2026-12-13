import { defineConfig } from 'vitest/config'

// Pure-logic tests (`*.test.ts`) run in the default 'node' environment - no
// DOM needed, and it keeps them fast. Integrated behaviour tests that
// render actual components (`*.integration.test.tsx` - tab switching,
// expand/collapse, selection, AOI drawing) need a DOM: each such file opts
// in with a `// @vitest-environment jsdom` pragma at its top. See
// README.md, "Test".
export default defineConfig({
  test: {
    include: ['src/**/*.test.ts', 'src/**/*.integration.test.tsx'],
    setupFiles: ['./src/testSupport/vitestSetup.ts'],
  },
})
