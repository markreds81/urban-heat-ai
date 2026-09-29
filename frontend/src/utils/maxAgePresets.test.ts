import { describe, expect, it } from 'vitest'

import { presetKeyFor } from './maxAgePresets'

describe('presetKeyFor', () => {
  it('matches each fixed preset exactly', () => {
    expect(presetKeyFor('0')).toBe('exact')
    expect(presetKeyFor('900')).toBe('15m')
    expect(presetKeyFor('1800')).toBe('30m')
    expect(presetKeyFor('3600')).toBe('1h')
  })

  it('falls back to custom for anything else, including empty/invalid input', () => {
    expect(presetKeyFor('')).toBe('custom')
    expect(presetKeyFor('120')).toBe('custom')
    expect(presetKeyFor('not-a-number')).toBe('custom')
    expect(presetKeyFor('3601')).toBe('custom')
  })
})
