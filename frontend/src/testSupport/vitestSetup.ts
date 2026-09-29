// Only exercised by *.integration.test.tsx files (see vitest.config.ts);
// pure-logic *.test.ts files never touch the DOM, so this has no effect on
// them. Extends vitest's `expect` with jest-dom matchers
// (toBeInTheDocument, toBeChecked, toHaveAttribute, ...).
import '@testing-library/jest-dom/vitest'
