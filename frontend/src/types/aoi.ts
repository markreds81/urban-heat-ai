/** Bounding box as [minLon, minLat, maxLon, maxLat] in EPSG:4326. */
export type BoundingBox4326 = [number, number, number, number]

/** Coordinate pair as [lon, lat] in EPSG:4326. */
export type LonLat = [number, number]

/** Essential, read-only description of the current Area Of Interest. */
export interface AoiSummary {
  /** Only polygons are supported in this sprint. */
  geometryType: 'Polygon'
  /** Geodesic area on the WGS84 ellipsoid, in square metres. */
  areaSquareMeters: number
  /** Number of distinct vertices of the outer ring (closing point excluded). */
  vertexCount: number
  /** Extent of the AOI, transformed to EPSG:4326. */
  boundingBox: BoundingBox4326
  /** Centre of the bounding box, in EPSG:4326. */
  center: LonLat
}
