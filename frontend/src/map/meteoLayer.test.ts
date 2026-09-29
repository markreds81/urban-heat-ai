import type Point from 'ol/geom/Point'
import { fromLonLat } from 'ol/proj'
import VectorSource from 'ol/source/Vector'
import { describe, expect, it } from 'vitest'

import { GEOGRAPHIC_PROJECTION, MAP_PROJECTION } from './config'
import { applyMeteoFeatures, setMeteoSelectionStyle } from './meteoLayer'
import type { LayerFeatureCollection } from '../types/meteo'

function sampleCollection(): LayerFeatureCollection {
  return {
    type: 'FeatureCollection',
    features: [
      {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [11.2558, 43.7696] },
        properties: {
          station_pkid: 7,
          station_display_name: 'Firenze',
          source: 'meteohub',
          network: 'sir-toscana',
          observation_pkid: 12345,
          variable_code: 'B12101',
          variable_name: 'Temperature/air temperature',
          value: 305.35,
          unit_code: 'K',
          unit_name: 'kelvin',
          observed_at: '2026-08-07T23:55:00Z',
          age_seconds: 0,
          reliable: null,
          context: { level_type: 103, level_value: 2000, level_type2: null, level_value2: null, timerange: [254, 0, 0] },
        },
      },
    ],
    meta: {
      variable: { pkid: 2, code: 'B12101', name: 'Temperature/air temperature', unit_code: 'K', unit_name: 'kelvin' },
      at: '2026-08-07T23:55:00Z',
      max_age_seconds: 3600,
      context: { level_type: 103, level_value: 2000, level_type2: null, level_value2: null, timerange: [254, 0, 0] },
    },
  }
}

describe('applyMeteoFeatures', () => {
  it('reprojects EPSG:4326 coordinates into the map view projection explicitly', () => {
    const source = new VectorSource()
    applyMeteoFeatures(source, sampleCollection(), () => '#000')

    const features = source.getFeatures()
    expect(features).toHaveLength(1)
    const geometry = features[0]!.getGeometry() as Point
    const coordinates = geometry.getCoordinates() as [number, number]

    const expected = fromLonLat([11.2558, 43.7696], MAP_PROJECTION)
    expect(coordinates[0]).toBeCloseTo(expected[0]!, 6)
    expect(coordinates[1]).toBeCloseTo(expected[1]!, 6)

    // Sanity check the fixture is not already in the view projection.
    expect(GEOGRAPHIC_PROJECTION).toBe('EPSG:4326')
    expect(MAP_PROJECTION).toBe('EPSG:3857')
  })

  it('preserves the original value and unit exactly, without converting them', () => {
    const source = new VectorSource()
    applyMeteoFeatures(source, sampleCollection(), () => '#000')

    const properties = source.getFeatures()[0]!.getProperties()
    expect(properties['value']).toBe(305.35)
    expect(properties['unit_code']).toBe('K')
  })

  it('uses the station pkid as a stable feature id', () => {
    const source = new VectorSource()
    applyMeteoFeatures(source, sampleCollection(), () => '#000')
    expect(source.getFeatureById(7)).not.toBeNull()
  })

  it('replaces previous features rather than accumulating them', () => {
    const source = new VectorSource()
    applyMeteoFeatures(source, sampleCollection(), () => '#000')
    applyMeteoFeatures(source, sampleCollection(), () => '#000')
    expect(source.getFeatures()).toHaveLength(1)
  })

  it('renders an empty collection as an empty source, not an error', () => {
    const source = new VectorSource()
    const empty: LayerFeatureCollection = { ...sampleCollection(), features: [] }
    applyMeteoFeatures(source, empty, () => '#000')
    expect(source.getFeatures()).toHaveLength(0)
  })
})

describe('setMeteoSelectionStyle', () => {
  it('does not throw and does not change which features are present', () => {
    const source = new VectorSource()
    applyMeteoFeatures(source, sampleCollection(), () => '#000')
    expect(() => setMeteoSelectionStyle(source, 7, () => '#000')).not.toThrow()
    expect(source.getFeatures()).toHaveLength(1)
  })
})
