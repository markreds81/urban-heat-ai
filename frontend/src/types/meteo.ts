/**
 * Mirrors backend/app/schemas/meteo.py and schemas/common.py exactly.
 * These are observed station measurements: not LST, not a UHI indicator,
 * not AI output. Values arrive already in their operational unit -
 * temperature in °C, relative humidity in % - and are never converted here
 * (see backend/README.md, "Units and values").
 */

/** One entry of the backend's static catalog of operational variables
 * (currently `temperature` and `humidity`). */
export interface VariableOut {
  code: string
  name: string
  /** Unit symbol as returned by the backend: `°C` or `%`. */
  unit: string
}

export interface VariablesOut {
  variables: VariableOut[]
}

/** Data provider (`uhai.meteo_source`). */
export interface SourceRef {
  pkid: number
  code: string
  display_name: string
}

/** Station network (`uhai.meteo_network`); `code` is unique only within its source. */
export interface NetworkRef {
  pkid: number
  code: string
  display_name: string
}

export interface StationRef {
  pkid: number
  /** Unique within the station's network, not globally. */
  code: string
  display_name: string
  source: SourceRef
  network: NetworkRef
}

/** Station/geographic scope actually applied to a request - echoed back so
 * a client never attributes one request's numbers to a different,
 * currently-selected-but-not-yet-applied scope. `network`/`source` are codes. */
export interface AvailabilityScope {
  network: string | null
  source: string | null
  /** [minLon, minLat, maxLon, maxLat] in EPSG:4326, or `null` for no geographic scope. */
  bbox: [number, number, number, number] | null
}

export interface AvailabilityFilters extends AvailabilityScope {
  station: number | null
}

/** Overall extent of one variable: only observations where that variable's
 * value is present are counted. The timestamps are `null` when `count` is 0. */
export interface AvailabilityOut {
  variable: VariableOut
  filters: AvailabilityFilters
  count: number
  first_observed_at: string | null
  last_observed_at: string | null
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
  variable: VariableOut
  granularity: 'day' | 'hour'
  start: string
  end: string
  scope: AvailabilityScope
  buckets: TimeBucketOut[]
}

/**
 * Companion to `LayerQueryMeta`: how many distinct stations would be
 * selected by the same `at`/`max_age_seconds`/variable/scope the layer
 * would use, without fetching every feature. `window_station_count` always
 * includes every station counted by `exact_station_count` (a match at
 * exactly `at` is also inside `[at - max_age_seconds, at]`) - see
 * backend/README.md, "Temporal availability: buckets and instant summary".
 */
export interface InstantAvailabilityOut {
  variable: VariableOut
  at: string
  max_age_seconds: number
  scope: AvailabilityScope
  exact_station_count: number
  window_station_count: number
}

export interface ObservationOut {
  pkid: number
  observed_at: string
  /** When the source system registered the observation; `null` when not
   * supplied by the source. Never the UHAI ingestion time. */
  registered_at: string | null
  /** Value of the requested variable, in that variable's unit; never null. */
  value: number
}

export interface PaginationMeta {
  limit: number
  offset: number
  returned: number
  has_more: boolean
}

export interface ObservationSeriesOut {
  station: StationRef
  variable: VariableOut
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
  station_code: string
  station_display_name: string
  /** Metres; `null` when unknown. */
  station_elevation: number | null
  source: SourceRef
  network: NetworkRef
  observation_pkid: number
  variable_code: string
  variable_name: string
  value: number
  unit: string
  observed_at: string
  registered_at: string | null
  age_seconds: number
}

export interface LayerFeature {
  type: 'Feature'
  geometry: GeoJSONPoint4326
  properties: LayerFeatureProperties
}

export interface LayerQueryMeta {
  variable: VariableOut
  at: string
  max_age_seconds: number
  scope: AvailabilityScope
}

export interface LayerFeatureCollection {
  type: 'FeatureCollection'
  features: LayerFeature[]
  meta: LayerQueryMeta
}
