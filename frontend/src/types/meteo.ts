/**
 * Mirrors backend/app/schemas/meteo.py and schemas/common.py exactly.
 * These are observed station measurements: not LST, not a UHI indicator,
 * not AI output. Values arrive already in the unit of their variable (e.g.
 * °C, %, hPa) and are never converted here (see backend/README.md, "Units
 * and values").
 */

/** One entry of the operational variable catalog (`uhai.meteo_variable`),
 * e.g. `AIR_TEMP`. Never hardcoded in the frontend: always from `/variables`. */
export interface VariableOut {
  code: string
  /** Human-readable label, e.g. "Air temperature". */
  display_name: string
  /** Unit symbol of every value of this variable, as returned by the backend. */
  unit: string
  description: string | null
  /** Angular quantity (e.g. wind direction): never averaged or coloured on a linear scale. */
  is_circular: boolean
}

/** Temporal processing and measurement level of an observation
 * (`uhai.meteo_context`). A `sum`/`mean`/`min`/`max` value refers to the
 * `period_seconds` interval ending at `observed_at` - it is not an
 * instantaneous measurement. */
export interface ContextOut {
  code: string
  processing: 'instant' | 'sum' | 'mean' | 'min' | 'max' | 'unknown'
  /** Seconds; `null` for instant/unknown processing. */
  period_seconds: number | null
  level_type: 'height_above_ground' | 'ground_surface' | 'unknown'
  /** Metres above ground; only for `height_above_ground`. */
  level_height: number | null
  description: string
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

/** The "Around Arezzo" circular filter actually applied: stations whose
 * geodesic distance (WGS84) from `center` is at most `radius_km`, border
 * included. Not a road distance. */
export interface CircleScope {
  /** Conventional centre of Arezzo, [longitude, latitude] in EPSG:4326. */
  center: [number, number]
  /** Kilometres. */
  radius_km: number
  crs: 'EPSG:4326'
}

/** Station/geographic scope actually applied to a request - echoed back so
 * a client never attributes one request's numbers to a different,
 * currently-selected-but-not-yet-applied scope. `network`/`source` are codes.
 * `spatial_mode` says which geographic filter applied: none (entire
 * network), `bbox`, or `circle`. */
export interface AvailabilityScope {
  network: string | null
  source: string | null
  spatial_mode: 'none' | 'bbox' | 'circle'
  /** [minLon, minLat, maxLon, maxLat] in EPSG:4326 when `spatial_mode` is `bbox`. */
  bbox: [number, number, number, number] | null
  /** The applied circle when `spatial_mode` is `circle`. */
  circle: CircleScope | null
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
  /** Code of one of the series' `contexts`. */
  context_code: string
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
  /** Definitions of the contexts used by `observations`. */
  contexts: ContextOut[]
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
  variable_display_name: string
  value: number
  unit: string
  context: ContextOut
  /** Observation instant; for interval statistics, the end of the interval. */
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
