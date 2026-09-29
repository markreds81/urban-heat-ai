import { fromLonLat } from 'ol/proj'

import { MAP_PROJECTION } from './config'
import type { MapContext } from './createMap'

/** Zoom applied when centering on a geolocated position - close enough to
 * see the immediate surroundings, well within MIN_ZOOM/MAX_ZOOM. */
export const GEOLOCATION_ZOOM = 14

/**
 * Recenters the map view on a geographic position. `lonLat` is always
 * EPSG:4326 (lon, lat) - e.g. straight from the browser's Geolocation API -
 * and is reprojected into the view's own projection here, explicitly.
 */
export function centerMapOnLonLat(context: MapContext, lonLat: [number, number], zoom = GEOLOCATION_ZOOM): void {
  const view = context.map.getView()
  view.setCenter(fromLonLat(lonLat, MAP_PROJECTION))
  view.setZoom(zoom)
}
