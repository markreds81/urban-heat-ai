import { describe, expect, it } from 'vitest'

import { appendContextParams, contextKey, formatContextLabel } from './context'
import type { ObservationContext } from '../types/meteo'

describe('appendContextParams', () => {
  it('sends every field as an exact value, including zero', () => {
    const context: ObservationContext = {
      level_type: 103,
      level_value: 0,
      level_type2: 0,
      level_value2: 2000,
      timerange: [254, 0, 0],
    }
    const params = new URLSearchParams()
    appendContextParams(params, context)
    expect(params.get('level_type')).toBe('103')
    expect(params.get('level_value')).toBe('0')
    expect(params.get('level_type2')).toBe('0')
    expect(params.get('level_value2')).toBe('2000')
    expect(params.get('timerange')).toBe('254,0,0')
  })

  it('sends null fields as the literal string "null", distinct from omitted', () => {
    const context: ObservationContext = {
      level_type: 1,
      level_value: null,
      level_type2: null,
      level_value2: null,
      timerange: null,
    }
    const params = new URLSearchParams()
    appendContextParams(params, context)
    expect(params.get('level_value')).toBe('null')
    expect(params.get('level_type2')).toBe('null')
    expect(params.get('level_value2')).toBe('null')
    expect(params.get('timerange')).toBe('null')
    // Every field is present (the layer endpoint requires all of them).
    expect(params.has('level_type')).toBe(true)
  })

  it('sends a NULL element inside a non-null timerange array', () => {
    const context: ObservationContext = {
      level_type: 1,
      level_value: null,
      level_type2: null,
      level_value2: null,
      timerange: [254, null, 0],
    }
    const params = new URLSearchParams()
    appendContextParams(params, context)
    expect(params.get('timerange')).toBe('254,null,0')
  })

  it('never uses a truthiness check that would drop a real zero', () => {
    // A naive `value || 'null'` would turn 0 into 'null'; this must not happen.
    const context: ObservationContext = {
      level_type: 0,
      level_value: 0,
      level_type2: 0,
      level_value2: 0,
      timerange: [0, 0, 0],
    }
    const params = new URLSearchParams()
    appendContextParams(params, context)
    expect(params.get('level_type')).toBe('0')
    expect(params.get('level_value')).toBe('0')
    expect(params.get('level_type2')).toBe('0')
    expect(params.get('level_value2')).toBe('0')
    expect(params.get('timerange')).toBe('0,0,0')
  })
})

describe('contextKey', () => {
  it('is stable and distinguishes different contexts', () => {
    const a: ObservationContext = { level_type: 103, level_value: 2000, level_type2: null, level_value2: null, timerange: [254, 0, 0] }
    const b: ObservationContext = { level_type: 103, level_value: 10000, level_type2: null, level_value2: null, timerange: [254, 0, 0] }
    expect(contextKey(a)).toBe(contextKey({ ...a }))
    expect(contextKey(a)).not.toBe(contextKey(b))
  })

  it('distinguishes a NULL timerange element from a structurally similar array', () => {
    const withNull: ObservationContext = { level_type: 1, level_value: null, level_type2: null, level_value2: null, timerange: [254, null, 0] }
    const withoutNull: ObservationContext = { level_type: 1, level_value: null, level_type2: null, level_value2: null, timerange: [254, 0, 0] }
    expect(contextKey(withNull)).not.toBe(contextKey(withoutNull))
  })
})

describe('formatContextLabel', () => {
  it('reports raw field values without inventing scientific meaning', () => {
    const context: ObservationContext = {
      level_type: 103,
      level_value: 2000,
      level_type2: null,
      level_value2: null,
      timerange: [254, 0, 0],
    }
    const label = formatContextLabel(context)
    expect(label).toContain('level_type: 103')
    expect(label).toContain('level_value: 2000')
    expect(label).toContain('level_type2: —')
    expect(label).toContain('timerange: [254, 0, 0]')
  })
})
