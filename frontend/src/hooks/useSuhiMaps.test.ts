import { describe, expect, it } from 'vitest'

import type { SuhiMapLayer } from '../types/suhi'
import { displayRangeFor } from './useSuhiMaps'

const layer = (id: string, kind: SuhiMapLayer['kind'], limit: number): SuhiMapLayer => ({
  id, label: id, kind, palette: 'diverging', description: '', unit: '°C', range: [-limit, limit],
})

describe('displayRangeFor', () => {
  it('keeps a layer range, but gives every SHAP layer the widest SHAP range', () => {
    const layers = [layer('a_observed', 'derived', 9.7), layer('shap_vegetation', 'explanation', 5.05),
      layer('shap_cropland', 'explanation', 0.19)]
    expect(displayRangeFor(layers[0]!, layers)).toEqual([-9.7, 9.7])
    expect(displayRangeFor(layers[2]!, layers)).toEqual([-5.05, 5.05])
  })
})
