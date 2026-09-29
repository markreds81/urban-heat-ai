import { describe, expect, it } from 'vitest'

import { createLatestRequestGuard } from './latestRequest'

describe('createLatestRequestGuard', () => {
  it('marks the most recently started token as current', () => {
    const guard = createLatestRequestGuard()
    const first = guard.start()
    const second = guard.start()
    expect(guard.isCurrent(first)).toBe(false)
    expect(guard.isCurrent(second)).toBe(true)
  })

  it('rejects a stale (older) request that resolves after a newer one', () => {
    // Simulates: request A starts, request B starts and resolves first,
    // then request A resolves late - A's result must be ignored.
    const guard = createLatestRequestGuard()
    const tokenA = guard.start()
    const tokenB = guard.start()

    expect(guard.isCurrent(tokenB)).toBe(true) // B resolves first: applied.
    expect(guard.isCurrent(tokenA)).toBe(false) // A resolves late: ignored.
  })

  it('accepts a single in-flight request', () => {
    const guard = createLatestRequestGuard()
    const token = guard.start()
    expect(guard.isCurrent(token)).toBe(true)
  })
})
