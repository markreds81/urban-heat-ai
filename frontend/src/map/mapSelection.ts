import type MapBrowserEvent from 'ol/MapBrowserEvent'

import type { MapContext } from './createMap'
import { suhiCellDrawnAt } from './suhiLayer'

/**
 * Any element on the map that Details can inspect. A plain, closed union
 * kept intentionally small - adding a future layer/detail type (e.g. a
 * satellite footprint) means adding one more variant here and one more
 * branch wherever this is matched, not a plugin/registry system.
 */
export type SelectableElement =
  | { kind: 'station'; pkid: number }
  | { kind: 'aoi' }
  | { kind: 'municipality'; code: string; name: string }
  /** A cell of the thermal raster, kept as the clicked view coordinate
   * (EPSG:3857): the cell is resolved against the grid of whichever map
   * collection is shown, so Details follows the chosen collection and day. */
  | { kind: 'mapCell'; coordinate: [number, number] }

export function sameSelectableElement(a: SelectableElement | null, b: SelectableElement | null): boolean {
  if (a === null || b === null) {
    return a === b
  }
  if (a.kind === 'station' && b.kind === 'station') {
    return a.pkid === b.pkid
  }
  if (a.kind === 'municipality' && b.kind === 'municipality') return a.code === b.code
  if (a.kind === 'mapCell' && b.kind === 'mapCell') {
    return a.coordinate[0] === b.coordinate[0] && a.coordinate[1] === b.coordinate[1]
  }
  return a.kind === b.kind
}

/**
 * Every selectable element under the clicked pixel, across the AOI,
 * meteo and municipality layers (one `forEachFeatureAtPixel` pass) and the
 * thermal raster (its drawn pixel), gathered together. This is
 * the mechanism that lets a click hitting both an AOI polygon and a
 * station marker be resolved deterministically (by the caller, e.g. with a
 * chooser) instead of depending on the relative order of two independent
 * OpenLayers `Select` interactions each reacting to the same click.
 */
export function selectableElementsAtEvent(context: MapContext, event: MapBrowserEvent): SelectableElement[] {
  const results: SelectableElement[] = []
  const seenStations = new Set<number>()
  context.map.forEachFeatureAtPixel(
    event.pixel,
    (feature, layer) => {
      if (layer === context.meteoLayer) {
        const pkid = feature.get('station_pkid')
        if (typeof pkid === 'number' && !seenStations.has(pkid)) {
          seenStations.add(pkid)
          results.push({ kind: 'station', pkid })
        }
      } else if (layer === context.municipalityLayer) {
        const code = feature.get('codcom')
        if (typeof code === 'string' && !results.some((r) => r.kind === 'municipality' && r.code === code)) {
          results.push({ kind: 'municipality', code, name: String(feature.get('display_name')) })
        }
      } else if (layer === context.aoiLayer) {
        if (!results.some((result) => result.kind === 'aoi')) {
          results.push({ kind: 'aoi' })
        }
      }
    },
    { layerFilter: (layer) => layer === context.meteoLayer || layer === context.aoiLayer || layer === context.municipalityLayer },
  )
  // The thermal raster has no features: it is hit when the clicked pixel is a drawn cell.
  const [x, y] = event.coordinate
  if (x !== undefined && y !== undefined && suhiCellDrawnAt(context.suhiLayer, event.pixel)) {
    results.push({ kind: 'mapCell', coordinate: [x, y] })
  }
  return results
}
