import type Feature from 'ol/Feature'
import { getCenter } from 'ol/extent'
import Polygon from 'ol/geom/Polygon'
import { toLonLat, transformExtent } from 'ol/proj'
import { getArea } from 'ol/sphere'

import type { AoiSummary, BoundingBox4326, LonLat } from '../types/aoi'
import { GEOGRAPHIC_PROJECTION, MAP_PROJECTION } from './config'

/**
 * Builds the summary shown in the inspector.
 *
 * The area is computed with `ol/sphere.getArea`, i.e. geodesically on the
 * WGS84 sphere: the planar area of the Web Mercator geometry would be
 * inflated by the projection, badly so at Italian latitudes.
 *
 * Returns `null` for anything that is not a polygon.
 */
export function describeAoi(feature: Feature): AoiSummary | null {
  const geometry = feature.getGeometry()
  if (!(geometry instanceof Polygon)) {
    return null
  }

  const areaSquareMeters = getArea(geometry, { projection: MAP_PROJECTION })

  const extent3857 = geometry.getExtent()
  const boundingBox = transformExtent(
    extent3857,
    MAP_PROJECTION,
    GEOGRAPHIC_PROJECTION,
  ) as BoundingBox4326
  const center = toLonLat(getCenter(extent3857), MAP_PROJECTION) as LonLat

  // The outer ring repeats its first coordinate to close the polygon.
  const outerRing = geometry.getLinearRing(0)
  const vertexCount = outerRing ? outerRing.getCoordinates().length - 1 : 0

  return {
    geometryType: 'Polygon',
    areaSquareMeters,
    vertexCount,
    boundingBox,
    center,
  }
}
