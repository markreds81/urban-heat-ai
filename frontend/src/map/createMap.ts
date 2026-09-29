import Map from 'ol/Map'
import View from 'ol/View'
import { singleClick } from 'ol/events/condition'
import Draw from 'ol/interaction/Draw'
import Select from 'ol/interaction/Select'
import TileLayer from 'ol/layer/Tile'
import VectorLayer from 'ol/layer/Vector'
import { fromLonLat } from 'ol/proj'
import OSM from 'ol/source/OSM'
import VectorSource from 'ol/source/Vector'

import {
  INITIAL_CENTER_LON_LAT,
  INITIAL_ZOOM,
  MAP_PROJECTION,
  MAX_ZOOM,
  MIN_ZOOM,
} from './config'
import { AOI_DRAW_STYLE, AOI_SELECTED_STYLE, AOI_STYLE } from './styles'

/**
 * Everything the React layer needs to drive the OpenLayers map.
 * The map instance is created and owned here; React only reacts to it.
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
  /** Click selection restricted to the AOI layer. */
  select: Select
  /** Source holding the currently loaded meteorological observations layer. */
  meteoSource: VectorSource
  meteoLayer: VectorLayer
  /**
   * Click selection restricted to the meteo layer, kept independent of
   * `select` (the AOI one) so neither interferes with the other. Styling is
   * managed entirely by src/map/meteoLayer.ts, not by this interaction
   * (`style: null` below), so it never overrides a feature's value colour.
   */
  meteoSelect: Select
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

  const map = new Map({
    target,
    layers: [baseLayer, aoiLayer, meteoLayer],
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

  // `singleClick` (and not `click`) so that the last click of the
  // double-click that closes a polygon does not immediately deselect it.
  const select = new Select({
    condition: singleClick,
    layers: [aoiLayer],
    style: AOI_SELECTED_STYLE,
  })
  map.addInteraction(select)

  const meteoSelect = new Select({
    condition: singleClick,
    layers: [meteoLayer],
    // Selection highlighting is applied per-feature by meteoLayer.ts.
    style: null,
  })
  map.addInteraction(meteoSelect)

  return { map, baseLayer, aoiSource, aoiLayer, draw, select, meteoSource, meteoLayer, meteoSelect }
}

/** Releases the map resources; call it when the container unmounts. */
export function disposeMap(context: MapContext): void {
  context.map.setTarget(undefined)
  context.map.dispose()
}
