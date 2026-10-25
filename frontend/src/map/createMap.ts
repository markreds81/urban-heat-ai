import Map from 'ol/Map'
import View from 'ol/View'
import Draw from 'ol/interaction/Draw'
import type ImageLayer from 'ol/layer/Image'
import TileLayer from 'ol/layer/Tile'
import VectorLayer from 'ol/layer/Vector'
import { fromLonLat } from 'ol/proj'
import type ImageStatic from 'ol/source/ImageStatic'
import OSM from 'ol/source/OSM'
import VectorSource from 'ol/source/Vector'

import {
  INITIAL_CENTER_LON_LAT,
  INITIAL_ZOOM,
  MAP_PROJECTION,
  MAX_ZOOM,
  MIN_ZOOM,
} from './config'
import { MUNICIPALITY_STYLE } from './municipalities'
import { createSuhiLayer } from './suhiLayer'
import { AOI_DRAW_STYLE, AOI_STYLE, RADIUS_OUTLINE_STYLE } from './styles'

/**
 * Everything the React layer needs to drive the OpenLayers map.
 * The map instance is created and owned here; React only reacts to it.
 *
 * Selection (which AOI/station is being inspected) is deliberately not an
 * OpenLayers `Select` interaction here: see hooks/useMapSelection.ts for
 * why a single, explicit hit-test on click replaces that.
 */
export interface MapContext {
  map: Map
  /** OpenStreetMap background layer. */
  baseLayer: TileLayer<OSM>
  /** Source holding the single Area Of Interest of this sprint. */
  aoiSource: VectorSource
  aoiLayer: VectorLayer
  /** Polygon drawing interaction, inactive until the user starts a drawing. */
  draw: Draw
  /** Source holding the currently loaded meteorological observations layer. */
  meteoSource: VectorSource
  meteoLayer: VectorLayer
  municipalitySource: VectorSource
  municipalityLayer: VectorLayer
  /** Outline of the applied "Around Arezzo" radius (map/radiusLayer.ts):
   * display only - never hit-tested by map/mapSelection.ts, never edited. */
  radiusSource: VectorSource
  radiusLayer: VectorLayer
  /** SUHI spatial-test raster overlay (map/suhiLayer.ts): display only,
   * drawn above the base map and below every vector layer. */
  suhiLayer: ImageLayer<ImageStatic>
}

/** Creates the OpenLayers map and its interactions on the given container. */
export function createMap(target: HTMLElement): MapContext {
  const baseLayer = new TileLayer({
    source: new OSM(),
    properties: { title: 'OpenStreetMap' },
  })

  const aoiSource = new VectorSource({ wrapX: false })
  const aoiLayer = new VectorLayer({
    source: aoiSource,
    style: AOI_STYLE,
    properties: { title: 'Area of Interest' },
  })

  // Each feature carries its own value-based style (src/map/meteoLayer.ts),
  // so this layer has no shared `style` option.
  const meteoSource = new VectorSource()
  const meteoLayer = new VectorLayer({
    source: meteoSource,
    properties: { title: 'Meteorological observations' },
  })

  const municipalitySource = new VectorSource({ wrapX: false })
  const municipalityLayer = new VectorLayer({ source: municipalitySource, style: MUNICIPALITY_STYLE, visible: false })

  const radiusSource = new VectorSource({ wrapX: false })
  const radiusLayer = new VectorLayer({
    source: radiusSource,
    style: RADIUS_OUTLINE_STYLE,
    properties: { title: 'Around Arezzo radius' },
  })

  const suhiLayer = createSuhiLayer()

  const map = new Map({
    target,
    layers: [baseLayer, suhiLayer, municipalityLayer, aoiLayer, radiusLayer, meteoLayer],
    view: new View({
      projection: MAP_PROJECTION,
      center: fromLonLat(INITIAL_CENTER_LON_LAT, MAP_PROJECTION),
      zoom: INITIAL_ZOOM,
      minZoom: MIN_ZOOM,
      maxZoom: MAX_ZOOM,
    }),
  })

  const draw = new Draw({
    source: aoiSource,
    type: 'Polygon',
    style: AOI_DRAW_STYLE,
  })
  draw.setActive(false)
  map.addInteraction(draw)

  return {
    map, baseLayer, aoiSource, aoiLayer, draw, meteoSource, meteoLayer, municipalitySource, municipalityLayer,
    radiusSource, radiusLayer, suhiLayer,
  }
}

/** Releases the map resources; call it when the container unmounts. */
export function disposeMap(context: MapContext): void {
  context.map.setTarget(undefined)
  context.map.dispose()
}
