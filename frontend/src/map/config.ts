/**
 * Map-wide configuration.
 *
 * CRS note: the view renders in Web Mercator (EPSG:3857), while every
 * coordinate exposed to the user (bounding box, centre) is expressed in
 * geographic coordinates (EPSG:4326). Transformations are always explicit.
 */

/** Projection used by the map view and by the AOI vector source. */
export const MAP_PROJECTION = 'EPSG:3857'

/** Geographic projection used to present coordinates to the user. */
export const GEOGRAPHIC_PROJECTION = 'EPSG:4326'

/** Initial view centre, in EPSG:4326 (lon, lat): central Italy. */
export const INITIAL_CENTER_LON_LAT: [number, number] = [12.5, 42.5]

/**
 * Conventional centre of the "Around Arezzo" scope, [longitude, latitude] in
 * EPSG:4326 - agreed with the maintainer, never the view centre, the browser
 * position or a municipality centroid. Mirrors backend/app/geo.py's
 * `AREZZO_CENTER_LON_LAT`, which is authoritative: the applied outline is
 * drawn from the centre echoed in the layer response, this copy is only
 * shown to describe the filter before loading.
 */
export const AREZZO_CENTER_LON_LAT: [number, number] = [11.88068, 43.46276]

/** Initial zoom level, framing most of the Italian peninsula. */
export const INITIAL_ZOOM = 6

export const MIN_ZOOM = 4
export const MAX_ZOOM = 19
