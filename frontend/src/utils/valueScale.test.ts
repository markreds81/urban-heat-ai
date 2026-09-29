import { describe, expect, it } from 'vitest'

import { colorForValue, computeValueRange, normalizeValue, UNSCALED_COLOR } from './valueScale'

describe('computeValueRange', () => {
  it('is null for no points', () => {
    expect(computeValueRange([])).toBeNull()
  })

  it('handles a single point without a divide-by-zero range', () => {
    expect(computeValueRange([42])).toEqual({ min: 42, max: 42 })
  })

  it('handles all-equal values', () => {
    expect(computeValueRange([10, 10, 10])).toEqual({ min: 10, max: 10 })
  })

  it('filters out unexpected non-finite values', () => {
    expect(computeValueRange([1, Number.NaN, 5, Number.POSITIVE_INFINITY])).toEqual({ min: 1, max: 5 })
  })

  it('is null when every value is unexpectedly non-finite', () => {
    expect(computeValueRange([Number.NaN, Number.POSITIVE_INFINITY])).toBeNull()
  })
})

describe('normalizeValue', () => {
  it('maps min/max to 0/1', () => {
    expect(normalizeValue(0, { min: 0, max: 10 })).toBe(0)
    expect(normalizeValue(10, { min: 0, max: 10 })).toBe(1)
    expect(normalizeValue(5, { min: 0, max: 10 })).toBe(0.5)
  })

  it('maps a single-value range to the midpoint, not NaN', () => {
    expect(normalizeValue(42, { min: 42, max: 42 })).toBe(0.5)
  })
})

describe('colorForValue', () => {
  it('returns a neutral colour when there is no range', () => {
    expect(colorForValue(5, null)).toBe(UNSCALED_COLOR)
  })

  it('returns a neutral colour for an unexpected non-finite value', () => {
    expect(colorForValue(Number.NaN, { min: 0, max: 10 })).toBe(UNSCALED_COLOR)
  })

  it('returns a real colour for a normal value within range', () => {
    const color = colorForValue(5, { min: 0, max: 10 })
    expect(color).toMatch(/^rgb\(\d+, \d+, \d+\)$/)
    expect(color).not.toBe(UNSCALED_COLOR)
  })
})
