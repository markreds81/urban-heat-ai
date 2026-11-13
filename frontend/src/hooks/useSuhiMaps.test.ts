import { describe, expect, it } from 'vitest'

import type { MapCollectionIndex, MapCollectionSummary } from '../types/maps'
import type { SuhiMapLayer } from '../types/suhi'
import { defaultCollection, defaultLayer, displayRangeFor, formatDateValue } from './useSuhiMaps'

const layer = (id: string, kind: SuhiMapLayer['kind'], limit: number): SuhiMapLayer => ({
  id, label: id, kind, palette: 'diverging', description: '', unit: '°C', range: [-limit, limit],
})
const summary = (id: string, role: MapCollectionSummary['role'], available: boolean): MapCollectionSummary => ({
  id, title: id, role, available, detail: null,
})

describe('displayRangeFor', () => {
  it('keeps a layer range, but gives every SHAP layer the widest SHAP range', () => {
    const layers = [layer('a_observed', 'derived', 9.7), layer('shap_vegetation', 'explanation', 5.05),
      layer('shap_cropland', 'explanation', 0.19)]
    expect(displayRangeFor(layers[0]!, layers)).toEqual([-9.7, 9.7])
    expect(displayRangeFor(layers[2]!, layers)).toEqual([-5.05, 5.05])
  })
})

describe('defaultCollection', () => {
  it('prefers an available main collection, then any available one', () => {
    expect(defaultCollection([summary('ab', 'exploratory', true), summary('lst', 'main', true)])).toBe('lst')
    expect(defaultCollection([summary('ab', 'exploratory', true), summary('lst', 'main', false)])).toBe('ab')
    expect(defaultCollection([summary('lst', 'main', false)])).toBeNull()
  })
})

describe('defaultLayer', () => {
  it('uses the role default when present, else the first layer', () => {
    const index = { role: 'main', layers: [layer('s3_lst', 'observed', 1), layer('lst_model', 'model', 1)] }
    expect(defaultLayer(index as MapCollectionIndex)).toBe('lst_model')
    expect(defaultLayer({ ...index, role: 'exploratory' } as MapCollectionIndex)).toBe('s3_lst')
  })
})

describe('formatDateValue', () => {
  it('formats °C, other units and missing values', () => {
    expect(formatDateValue({ id: 'a', label: '', unit: '°C', value: -0.5, signed: true })).toBe('-0.50 °C')
    expect(formatDateValue({ id: 'b', label: '', unit: 'min', value: 7.25, signed: true })).toBe('+7.3 min')
    expect(formatDateValue({ id: 'c', label: '', unit: '%', value: null, signed: false })).toBe('—')
  })
})
