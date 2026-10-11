import Feature from 'ol/Feature'
import Polygon, { circular } from 'ol/geom/Polygon'
import type VectorSource from 'ol/source/Vector'

import type { LonLat } from '../types/aoi'
import { GEOGRAPHIC_PROJECTION, MAP_PROJECTION } from './config'

/** Vertices of the outline: smooth at any zoom useful for a city radius. */
const OUTLINE_VERTICES = 128

/**
 * Geodesic circle of `radiusKm` around `center` ([lon, lat], EPSG:4326),
 * reprojected explicitly to the map projection (EPSG:3857).
 *
 * The vertices are computed on the sphere in geographic coordinates
 * (`ol/geom/Polygon`'s `circular`), *then* transformed: a circle of
 * `radiusKm * 1000` Web Mercator units would be about 1.38 times too small
 * at Arezzo's latitude. Indicative only - the authoritative filter is the
 * backend's `ST_DWithin` on the WGS84 spheroid, which differs from this
 * spherical outline by well under 1%.
 */
export function radiusOutlineGeometry(center: LonLat, radiusKm: number): Polygon {
  const outline = circular(center, radiusKm * 1000, OUTLINE_VERTICES)
  outline.transform(GEOGRAPHIC_PROJECTION, MAP_PROJECTION)
  return outline
}

/** Replaces the outline with the circle of the applied scope. Never moves
 * or zooms the view. */
export function showRadiusOutline(source: VectorSource, center: LonLat, radiusKm: number): void {
  source.clear()
  source.addFeature(new Feature(radiusOutlineGeometry(center, radiusKm)))
}

export function clearRadiusOutline(source: VectorSource): void {
  source.clear()
}
