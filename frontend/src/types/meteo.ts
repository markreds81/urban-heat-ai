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
  /** [minLon, minLat, maxLon, maxLat] in EPSG:4326, or `null` for no geographic scope. */
  bbox: [number, number, number, number] | null
}

export interface AvailabilityOut {
  variable: VariableRef
  filters: AvailabilityFilters
  contexts: AvailabilityContextOut[]
}

/** Station/geographic scope actually applied to a request - echoed back so
 * a client never attributes one request's numbers to a different,
 * currently-selected-but-not-yet-applied scope. */
export interface AvailabilityScope {
  network: string | null
  source: string | null
  bbox: [number, number, number, number] | null
}

/**
 * One `[start, end)` UTC interval from `/availability/buckets`.
 * `station_count` is the number of *distinct* stations with at least one
 * observation anywhere in the interval (a station with several
 * observations in it is still counted once) - not the number of stations
 * with an observation exactly at `start`. An interval with no observations
 * is still present, with both counts `0`, never omitted.
 */
export interface TimeBucketOut {
  start: string
  end: string
  station_count: number
  observation_count: number
}

export interface AvailabilityBucketsOut {
  variable: VariableRef
  context: ObservationContext
  granularity: 'day' | 'hour'
  start: string
  end: string
  scope: AvailabilityScope
  buckets: TimeBucketOut[]
}

/**
 * Companion to `LayerQueryMeta`: how many distinct stations would be
 * selected by the same `at`/`max_age_seconds`/context/scope the layer
 * would use, without fetching every feature. `window_station_count` always
 * includes every station counted by `exact_station_count` (a match at
 * exactly `at` is also inside `[at - max_age_seconds, at]`) - see
 * backend/README.md, "Temporal availability: buckets and instant summary".
 */
export interface InstantAvailabilityOut {
  variable: VariableRef
  at: string
  max_age_seconds: number
  context: ObservationContext
  scope: AvailabilityScope
  exact_station_count: number
  window_station_count: number
}

export interface StationRef {
  pkid: number
  display_name: string
  source: string
  network: string
}

export interface ObservationOut {
  pkid: number
  observed_at: string
  value: number
  reliable: boolean | null
  context: ObservationContext
}

export interface PaginationMeta {
  limit: number
  offset: number
  returned: number
  has_more: boolean
}

export interface ObservationSeriesOut {
  station: StationRef
  variable: VariableRef
  start: string
  end: string
  pagination: PaginationMeta
  observations: ObservationOut[]
}

export interface GeoJSONPoint4326 {
  type: 'Point'
  /** [longitude, latitude] in EPSG:4326. */
  coordinates: [number, number]
}

export interface LayerFeatureProperties {
  station_pkid: number
  station_display_name: string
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
