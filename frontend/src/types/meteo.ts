/**
 * Mirrors backend/app/schemas/meteo.py and schemas/common.py exactly.
 * These are observed station measurements: not LST, not a UHI indicator,
 * not AI output. Values stay in their original WMO unit (see
 * backend/README.md, "Units, values and reliability").
 */

export interface UnitOut {
  pkid: number
  code: string
  name: string
  wmo_uri: string | null
}

export interface VariableOut {
  pkid: number
  code: string
  wmo_fxy: string | null
  name: string | null
  unit: UnitOut | null
}

export interface VariablesOut {
  variables: VariableOut[]
}

/**
 * Full MeteoHub measurement context (both vertical level pairs and the
 * 3-element `timerange` indicator). Any field, and any individual element
 * of `timerange`, may legitimately be `null` — that is data, not a missing
 * value to hide. See database/init/30-meteo-context.sql and
 * backend/README.md, "Measurement context".
 */
export interface ObservationContext {
  level_type: number | null
  level_value: number | null
  level_type2: number | null
  level_value2: number | null
  timerange: [number | null, number | null, number | null] | null
}

export interface VariableRef {
  pkid: number
  code: string
  name: string | null
  unit_code: string | null
  unit_name: string | null
}

export interface AvailabilityContextOut {
  context: ObservationContext
  count: number
  first_observed_at: string
  last_observed_at: string
}

export interface AvailabilityFilters {
  station: number | null
  network: string | null
}

export interface AvailabilityOut {
  variable: VariableRef
  filters: AvailabilityFilters
  contexts: AvailabilityContextOut[]
}

export interface GeoJSONPoint4326 {
  type: 'Point'
  /** [longitude, latitude] in EPSG:4326. */
  coordinates: [number, number]
}

export interface LayerFeatureProperties {
  station_pkid: number
  station_name: string
  source: string
  network: string
  observation_pkid: number
  variable_code: string
  variable_name: string | null
  value: number
  unit_code: string | null
  unit_name: string | null
  observed_at: string
  age_seconds: number
  reliable: boolean | null
  context: ObservationContext
}

export interface LayerFeature {
  type: 'Feature'
  geometry: GeoJSONPoint4326
  properties: LayerFeatureProperties
}

export interface LayerQueryMeta {
  variable: VariableRef
  at: string
  max_age_seconds: number
  context: ObservationContext
}

export interface LayerFeatureCollection {
  type: 'FeatureCollection'
  features: LayerFeature[]
  meta: LayerQueryMeta
}
