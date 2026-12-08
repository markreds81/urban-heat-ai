/**
 * A `MapContext` for tests: real, standalone OpenLayers objects for
 * everything that works without a rendered map (`VectorSource`,
 * `VectorLayer`, `Draw` - construction, events, `getFeatures()` all work
 * headlessly), and a minimal hand-written stand-in only for `map` itself
 * (hit-testing via `forEachFeatureAtPixel` needs a rendered frame, which
 * jsdom cannot provide without a native canvas dependency this project
 * deliberately does not add). Tests drive hit-testing via `setHits`/`click`
 * instead of real pixel coordinates.
 */
import type Feature from 'ol/Feature'
import Draw from 'ol/interaction/Draw'
import ImageLayer from 'ol/layer/Image'
import VectorLayer from 'ol/layer/Vector'
import VectorSource from 'ol/source/Vector'
import View from 'ol/View'

import type { MapContext } from '../map/createMap'

type SingleClickHandler = (event: { pixel: [number, number]; coordinate: [number, number] }) => void

export interface FakeHit {
  /** Only `station_pkid` (read via `feature.get('station_pkid')`, exactly
   * like map/mapSelection.ts) matters for a meteo hit. */
  feature: Pick<Feature, 'get'>
  layer: 'aoi' | 'meteo' | 'municipality'
}

export function fakeStationFeature(pkid: number): Pick<Feature, 'get'> {
  return { get: (key: string) => (key === 'station_pkid' ? pkid : undefined) } as Pick<Feature, 'get'>
}

export interface FakeMapContext {
  context: MapContext
  setHits: (hits: FakeHit[]) => void
  /** Simulates a `singleclick` on the map (pixel is irrelevant - see `setHits`). */
  click: () => void
}

export function createFakeMapContext(): FakeMapContext {
  const aoiSource = new VectorSource()
  const aoiLayer = new VectorLayer({ source: aoiSource })
  const meteoSource = new VectorSource()
  const meteoLayer = new VectorLayer({ source: meteoSource })
  const municipalitySource = new VectorSource()
  const municipalityLayer = new VectorLayer({ source: municipalitySource })
  const radiusSource = new VectorSource()
  const radiusLayer = new VectorLayer({ source: radiusSource })
  const suhiCellSource = new VectorSource()
  const draw = new Draw({ source: aoiSource, type: 'Polygon' })
  draw.setActive(false)

  let hits: FakeHit[] = []
  const clickHandlers = new Set<SingleClickHandler>()
  // A real, headless `ol/View` - construction and get/setCenter/setZoom all
  // work without a rendered frame, unlike the hit-testing below.
  const view = new View({ center: [0, 0], zoom: 0 })

  const fakeMap = {
    getView: () => view,
    on(type: string, handler: SingleClickHandler) {
      if (type === 'singleclick') {
        clickHandlers.add(handler)
      }
    },
    un(type: string, handler: SingleClickHandler) {
      if (type === 'singleclick') {
        clickHandlers.delete(handler)
      }
    },
    forEachFeatureAtPixel(
      _pixel: unknown,
      callback: (feature: Pick<Feature, 'get'>, layer: VectorLayer) => unknown,
    ) {
      for (const hit of hits) {
        const layer = hit.layer === 'aoi' ? aoiLayer : hit.layer === 'municipality' ? municipalityLayer : meteoLayer
        const result = callback(hit.feature, layer)
        if (result) {
          return result
        }
      }
      return undefined
    },
  }

  const context = {
    map: fakeMap,
    baseLayer: { setVisible: () => undefined },
    aoiSource,
    aoiLayer,
    draw,
    meteoSource,
    meteoLayer,
    municipalitySource,
    municipalityLayer,
    radiusSource,
    radiusLayer,
    suhiLayer: new ImageLayer({ visible: false }),
    suhiCellSource,
    suhiCellLayer: new VectorLayer({ source: suhiCellSource }),
  } as unknown as MapContext

  return {
    context,
    setHits: (newHits) => {
      hits = newHits
    },
    click: () => {
      const event = { pixel: [0, 0] as [number, number], coordinate: [0, 0] as [number, number] }
      for (const handler of [...clickHandlers]) {
        handler(event)
      }
    },
  }
}
