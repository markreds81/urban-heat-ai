import type Feature from 'ol/Feature'
import GeoJSON from 'ol/format/GeoJSON'
import type Select from 'ol/interaction/Select'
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

/**
 * Keeps the `Select` interaction's own selected-features bookkeeping in
 * sync with `stationPkid` (the application's single source of truth for
 * "which station is selected").
 *
 * OpenLayers' `Select` interaction tracks "currently selected" internally,
 * in `select.getFeatures()`, and only fires a new `select` event for a
 * feature that is *not already* in that collection - clicking an
 * already-selected feature again is a no-op and fires nothing. If the
 * detail panel is closed by a plain React state change (e.g. a "Close"
 * button) without also clearing this collection, OpenLayers still believes
 * that station is selected: clicking the very same station again then does
 * nothing, and the panel cannot be reopened. Calling this function whenever
 * the application changes the selected station from anywhere other than
 * the interaction's own `select` event (which already keeps its collection
 * correct on its own) avoids that divergence.
 *
 * Mutating `select.getFeatures()` directly does not dispatch a `select`
 * event (that only happens from the interaction's own pointer-event
 * handling), so this never re-triggers a `select` listener or loops back
 * into application state.
 */
export function syncMeteoSelection(select: Select, source: VectorSource, stationPkid: number | null): void {
  const collection = select.getFeatures()
  collection.clear()
  if (stationPkid !== null) {
    const feature = source.getFeatureById(stationPkid)
    if (feature) {
      collection.push(feature)
    }
  }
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
