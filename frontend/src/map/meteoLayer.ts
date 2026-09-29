import type Feature from 'ol/Feature'
import GeoJSON from 'ol/format/GeoJSON'
import type VectorSource from 'ol/source/Vector'

import { GEOGRAPHIC_PROJECTION, MAP_PROJECTION } from './config'
import { meteoPointStyle } from './meteoStyle'
import type { LayerFeatureCollection, LayerFeatureProperties } from '../types/meteo'

const geoJsonFormat = new GeoJSON()

/**
 * Replaces `source`'s features with `featureCollection`'s, reprojecting
 * explicitly from the backend's EPSG:4326 GeoJSON to the map view's
 * projection (EPSG:3857) - never an implicit default projection (see
 * AGENTS.md, "GIS principles"). The station's own `pkid` is used as the
 * OpenLayers feature id, so a later reload can look a station back up
 * (`source.getFeatureById`) regardless of feature order.
 *
 * Does not touch any other layer/source, and does not recreate `source`
 * itself, so map view state (centre/zoom) and every other layer/interaction
 * are left alone.
 */
export function applyMeteoFeatures(
  source: VectorSource,
  featureCollection: LayerFeatureCollection,
  colorForValue: (value: number) => string,
): Feature[] {
  const features = geoJsonFormat.readFeatures(featureCollection, {
    dataProjection: GEOGRAPHIC_PROJECTION,
    featureProjection: MAP_PROJECTION,
  }) as Feature[]

  for (const feature of features) {
    const properties = feature.getProperties() as LayerFeatureProperties
    feature.setId(properties.station_pkid)
    feature.setStyle(meteoPointStyle(colorForValue(properties.value), false))
  }

  source.clear()
  source.addFeatures(features)
  return features
}

export function clearMeteoFeatures(source: VectorSource): void {
  source.clear()
}

/** Applies (or clears) the selected-station highlight on the map. */
export function setMeteoSelectionStyle(
  source: VectorSource,
  stationPkid: number | null,
  colorForValue: (value: number) => string,
): void {
  for (const feature of source.getFeatures()) {
    const properties = feature.getProperties() as LayerFeatureProperties
    const selected = properties.station_pkid === stationPkid
    feature.setStyle(meteoPointStyle(colorForValue(properties.value), selected))
  }
}
