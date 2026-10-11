import { describe, expect, it } from 'vitest'

import { toLonLat } from 'ol/proj'
import { getDistance } from 'ol/sphere'
import VectorSource from 'ol/source/Vector'

import { AREZZO_CENTER_LON_LAT } from './config'
import { clearRadiusOutline, radiusOutlineGeometry, showRadiusOutline } from './radiusLayer'

describe('radiusOutlineGeometry', () => {
  it('puts every vertex at the requested geodesic distance from the centre', () => {
    const outline = radiusOutlineGeometry(AREZZO_CENTER_LON_LAT, 30)
    const ring = outline.getCoordinates()[0]!
    expect(ring.length).toBeGreaterThan(64)
    for (const vertex of ring) {
      // Back to EPSG:4326 explicitly, then a geodesic distance in metres.
      const distance = getDistance(AREZZO_CENTER_LON_LAT, toLonLat(vertex, 'EPSG:3857'))
      expect(Math.abs(distance - 30_000)).toBeLessThan(30)
    }
  })

  it('is not a circle of N x 1000 Web Mercator units', () => {
    const extent = radiusOutlineGeometry(AREZZO_CENTER_LON_LAT, 10).getExtent()
    const widthInMapUnits = extent[2]! - extent[0]!
    // Mercator scale at about 43.5 degrees N is 1 / cos(43.5) = 1.38.
    expect(widthInMapUnits / 20_000).toBeCloseTo(1 / Math.cos((43.46276 * Math.PI) / 180), 1)
  })
})

describe('showRadiusOutline / clearRadiusOutline', () => {
  it('keeps exactly one outline feature and clears it', () => {
    const source = new VectorSource()
    showRadiusOutline(source, AREZZO_CENTER_LON_LAT, 30)
    showRadiusOutline(source, AREZZO_CENTER_LON_LAT, 10)
    expect(source.getFeatures()).toHaveLength(1)
    clearRadiusOutline(source)
    expect(source.getFeatures()).toHaveLength(0)
  })
})
