import { describe, expect, it } from 'vitest'

import type { ContextOut, LayerFeature } from '../types/meteo'
import { describeContext, summarizeContexts } from './contextDisplay'

function context(overrides: Partial<ContextOut>): ContextOut {
  return {
    code: 'C', processing: 'instant', period_seconds: null, level_type: 'unknown', level_height: null,
    description: '', ...overrides,
  }
}

describe('describeContext', () => {
  it('describes instantaneous values with their height', () => {
    expect(describeContext(context({ level_type: 'height_above_ground', level_height: 2 })))
      .toBe('Instantaneous, 2 m above ground')
  })

  it('never presents an accumulation as instantaneous', () => {
    expect(describeContext(context({ processing: 'sum', period_seconds: 900, level_type: 'ground_surface' })))
      .toBe('Accumulated over 15 min ending at the observed time, at ground surface')
  })

  it('says when processing and height are undocumented', () => {
    expect(describeContext(context({ processing: 'unknown' })))
      .toBe('Temporal processing not documented, measurement height not documented')
  })
})

describe('summarizeContexts', () => {
  it('counts stations per distinct context in order of appearance', () => {
    const feature = (code: string) => ({ properties: { context: context({ code }) } }) as LayerFeature
    expect(summarizeContexts([feature('A'), feature('B'), feature('A')]).map((c) => [c.context.code, c.stations]))
      .toEqual([['A', 2], ['B', 1]])
  })
})
