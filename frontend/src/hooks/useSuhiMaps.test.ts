import { describe, expect, it } from 'vitest'

import type { MapCollectionIndex, MapCollectionSummary } from '../types/maps'
import type { SuhiLayerValues, SuhiMapLayer } from '../types/suhi'
import { alternativeLayer, cellLayerValues, commonScalePeers, defaultCollection, defaultLayer, displayRangeFor, formatDateValue } from './useSuhiMaps'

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

  it('with the common scale, unites observed and estimated layers of the same quantity only', () => {
    const seq = (id: string, kind: SuhiMapLayer['kind'], range: [number, number]): SuhiMapLayer => ({
      ...layer(id, kind, 1), palette: 'sequential', range })
    const layers = [seq('lst_model', 'model', [6.74, 44.91]), seq('s3_lst', 'observed', [0.62, 43.63]),
      seq('lst_observed', 'observed', [12.77, 47.67]), layer('suhi_model', 'model', 13.98),
      layer('suhi_observed', 'derived', 16.67), layer('a_observed', 'derived', 9.7)]
    expect(displayRangeFor(layers[0]!, layers)).toEqual([6.74, 44.91])
    expect(displayRangeFor(layers[0]!, layers, true)).toEqual([0.62, 47.67])
    expect(displayRangeFor(layers[3]!, layers, true)).toEqual([-16.67, 16.67])
    // A has no counterpart here and never joins the SUHI scale.
    expect(displayRangeFor(layers[5]!, layers, true)).toEqual([-9.7, 9.7])
    expect(commonScalePeers(layers[5]!, layers)).toEqual([])
    expect(commonScalePeers(layers[4]!, layers).map((l) => l.id)).toEqual(['suhi_model'])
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

describe('cellLayerValues', () => {
  it('scales each loaded layer at the cell, keeps missing values as null and skips unloaded layers', () => {
    const lst = layer('lst_model', 'model', 50)
    const suhi = layer('suhi_model', 'model', 10)
    const shap = layer('shap_vegetation', 'explanation', 5)
    const values = (l: SuhiMapLayer, v: (number | null)[]): SuhiLayerValues => ({ date: 'd', layer: l, scale: 0.01, values: v })
    const loaded = { lst_model: values(lst, [2512, 3001]), suhi_model: values(suhi, [null, -125]) }
    expect(cellLayerValues([lst, suhi, shap], loaded, 0)).toEqual([
      { layer: lst, value: 25.12 }, { layer: suhi, value: null }])
    expect(cellLayerValues([lst, suhi], loaded, 1)[1]?.value).toBeCloseTo(-1.25)
  })
})

describe('alternativeLayer', () => {
  it('offers the estimate of the same quantity the day has, else the collection default', () => {
    const layers = [layer('lst_model', 'model', 1), layer('suhi_model', 'model', 1), layer('s3_lst', 'observed', 1),
      layer('lst_observed', 'observed', 1), layer('suhi_observed', 'derived', 1)]
    const noLandsat = ['lst_model', 's3_lst', 'suhi_model']
    expect(alternativeLayer('lst_observed', layers, noLandsat, 'lst_model')?.id).toBe('lst_model')
    expect(alternativeLayer('suhi_observed', layers, noLandsat, 'lst_model')?.id).toBe('suhi_model')
    // SUHI estimate missing (rural reference under-covered): fall back to the default.
    expect(alternativeLayer('suhi_observed', layers, ['lst_model', 's3_lst'], 'lst_model')?.id).toBe('lst_model')
    expect(alternativeLayer('suhi_observed', layers, [], 'lst_model')).toBeNull()
  })
})
