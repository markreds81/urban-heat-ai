import { describe, expect, it } from 'vitest'

import type MapBrowserEvent from 'ol/MapBrowserEvent'
import type Layer from 'ol/layer/Layer'

import { createFakeMapContext } from '../testSupport/fakeMapContext'
import { selectableElementsAtEvent } from './mapSelection'

describe('selectableElementsAtEvent', () => {
  it('never hit-tests the radius outline layer', () => {
    const { context } = createFakeMapContext()
    let layerFilter: ((layer: Layer) => boolean) | undefined
    const original = context.map.forEachFeatureAtPixel.bind(context.map)
    context.map.forEachFeatureAtPixel = ((pixel, callback, options) => {
      layerFilter = options?.layerFilter
      return original(pixel, callback, options)
    }) as typeof context.map.forEachFeatureAtPixel

    selectableElementsAtEvent(context, { pixel: [0, 0], coordinate: [0, 0] } as unknown as MapBrowserEvent)

    expect(layerFilter).toBeDefined()
    expect(layerFilter!(context.radiusLayer)).toBe(false)
    expect(layerFilter!(context.meteoLayer)).toBe(true)
    expect(layerFilter!(context.aoiLayer)).toBe(true)
    expect(layerFilter!(context.municipalityLayer)).toBe(true)
  })
})
