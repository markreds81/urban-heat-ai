/**
 * Typed client for the backend read API (README.md, "API del backend"). Every call
 * returns an `ApiResult`, never throws, and distinguishes:
 *
 * - `network`: the backend could not be reached at all (down, wrong URL,
 *   CORS, DNS...);
 * - `http`: the backend answered with a non-2xx status (e.g. 422 invalid
 *   parameters, 503 not ready, 500);
 * - `invalid_response`: the backend answered 2xx, but its body could not be
 *   read/decoded as JSON (truncated response, connection dropped mid-read);
 * - `aborted`: the caller cancelled the request (see utils/latestRequest.ts)
 *   - not an error the UI should report. This can happen while the status
 *   line has already arrived but the body is still being read, so both the
 *   success and the HTTP-error path check for it explicitly, not just the
 *   initial `fetch()` call.
 *
 * The base URL is configurable via `VITE_UHAI_API_BASE_URL` (see
 * frontend/.env.example) so no component hardcodes it.
 */
import type {
  AvailabilityBucketsOut, AvailabilityOut, InstantAvailabilityOut, LayerFeatureCollection,
  ObservationSeriesOut, VariablesOut,
} from '../types/meteo'

/** [minLon, minLat, maxLon, maxLat] in EPSG:4326 - see backend/app/geo.py. */
export type BoundingBox = [number, number, number, number]

/**
 * At most one geographic filter per request - see backend/app/geo.py. The
 * backend rejects `bbox` and `radius_km` together, so this type cannot
 * express both. Omit the scope for the entire network.
 */
export type GeoScope =
  | { kind: 'bbox'; bbox: BoundingBox }
  /** Kilometres from the conventional centre of Arezzo (fixed by the backend). */
  | { kind: 'radius'; radiusKm: number }

function appendScopeParams(params: URLSearchParams, scope: GeoScope | undefined): void {
  if (scope?.kind === 'bbox') {
    params.set('bbox', scope.bbox.join(','))
  } else if (scope?.kind === 'radius') {
    params.set('radius_km', String(scope.radiusKm))
  }
}

const DEFAULT_BASE_URL = 'http://127.0.0.1:8000'

const BASE_URL = import.meta.env.VITE_UHAI_API_BASE_URL ?? DEFAULT_BASE_URL

/**
 * Mirrors backend/app/services/meteo.py's `MAX_AGE_SECONDS` (100 years):
 * the backend rejects anything above this with 422 anyway, but validating
 * it here avoids a pointless round trip. Keep the two in sync.
 */
export const MAX_AGE_SECONDS_LIMIT = 100 * 365 * 24 * 3600

/**
 * Mirrors backend/app/geo.py's `MAX_RADIUS_KM`: the "Around Arezzo" filter
 * is for one city's surroundings, and 1000 km already covers all of Italy.
 * Keep the two in sync.
 */
export const MAX_RADIUS_KM = 1000

export type ApiError =
  | { kind: 'network'; message: string }
  | { kind: 'http'; status: number; detail: string }
  | { kind: 'invalid_response'; message: string }
  | { kind: 'aborted' }

export type ApiResult<T> = { ok: true; data: T } | { ok: false; error: ApiError }

/** Shared human-readable message for any `ApiError` - every hook that calls
 * this client (useMeteoLayer.ts, useAvailabilityCalendar.ts,
 * useStationObservations.ts) reports failures identically. */
export function describeApiError(error: ApiError): string {
  switch (error.kind) {
    case 'network':
      return `Backend unavailable: ${error.message}`
    case 'http':
      return error.status === 503 ? 'Backend not ready (database unavailable).' : error.detail
    case 'invalid_response':
      return `Backend returned an invalid response: ${error.message}`
    case 'aborted':
      return 'Request cancelled.'
  }
}

interface RequestOptions {
  signal?: AbortSignal
}

function isAbortError(cause: unknown): boolean {
  return cause instanceof DOMException && cause.name === 'AbortError'
}

function describeNetworkFailure(cause: unknown): string {
  if (cause instanceof Error) {
    return cause.message
  }
  return 'the backend could not be reached'
}

function describeInvalidResponse(cause: unknown): string {
  if (cause instanceof Error) {
    return cause.message
  }
  return 'the response body could not be read'
}

/**
 * Reads and JSON-decodes `response`'s body, never throwing: a truncated
 * response or a connection dropped mid-read rejects `response.json()`, and
 * without this wrapper that rejection would propagate out of `request()`
 * as a rejected promise instead of the `ApiResult` every caller expects
 * (callers only attach `.then()`, so a rejection here would otherwise leave
 * a `loading` state stuck forever with no error surfaced). An abort that
 * happens while the body is still being read is recognized here too, not
 * just around the initial `fetch()` call.
 */
async function readJsonBody<T>(response: Response): Promise<{ ok: true; data: T } | { ok: false; error: ApiError }> {
  try {
    return { ok: true, data: (await response.json()) as T }
  } catch (cause) {
    if (isAbortError(cause)) {
      return { ok: false, error: { kind: 'aborted' } }
    }
    return { ok: false, error: { kind: 'invalid_response', message: describeInvalidResponse(cause) } }
  }
}

/** FastAPI's own validation errors use a structured list; this backend's
 * custom handlers (NotFoundError/ValidationError) use a plain string (see
 * backend/app/main.py). Both are handled without assuming either shape. An
 * error response whose body itself cannot be read/decoded still falls back
 * to a generic status-based message here (it does not become a distinct
 * `invalid_response` error - the request did fail with this HTTP status,
 * that part is not in doubt), except when the read was aborted, which is
 * propagated as-is so it is never shown as an error to the user. */
async function readErrorDetail(response: Response): Promise<{ detail: string } | { error: ApiError }> {
  const parsed = await readJsonBody<unknown>(response)
  if (!parsed.ok) {
    if (parsed.error.kind === 'aborted') {
      return { error: parsed.error }
    }
    return { detail: `request failed with status ${response.status}` }
  }
  const body = parsed.data
  if (typeof body === 'object' && body !== null && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') {
      return { detail }
    }
    if (Array.isArray(detail)) {
      return {
        detail: detail
          .map((item) =>
            typeof item === 'object' && item !== null && 'msg' in item
              ? String((item as { msg: unknown }).msg)
              : JSON.stringify(item),
          )
          .join('; '),
      }
    }
  }
  return { detail: `request failed with status ${response.status}` }
}

/** Absolute URL of a backend path, e.g. for an image an OpenLayers source loads itself. */
export function apiUrl(path: string): string {
  return new URL(path, BASE_URL).toString()
}

export async function request<T>(path: string, params: URLSearchParams | undefined, options: RequestOptions): Promise<ApiResult<T>> {
  const url = new URL(path, BASE_URL)
  if (params) {
    url.search = params.toString()
  }

  let response: Response
  try {
    response = await fetch(url, { signal: options.signal })
  } catch (cause) {
    if (isAbortError(cause)) {
      return { ok: false, error: { kind: 'aborted' } }
    }
    return { ok: false, error: { kind: 'network', message: describeNetworkFailure(cause) } }
  }

  if (!response.ok) {
    const errorDetail = await readErrorDetail(response)
    if ('error' in errorDetail) {
      return { ok: false, error: errorDetail.error }
    }
    return { ok: false, error: { kind: 'http', status: response.status, detail: errorDetail.detail } }
  }

  const parsedBody = await readJsonBody<T>(response)
  if (!parsedBody.ok) {
    return { ok: false, error: parsedBody.error }
  }
  return { ok: true, data: parsedBody.data }
}

export function fetchVariables(options: RequestOptions = {}): Promise<ApiResult<VariablesOut>> {
  return request<VariablesOut>('/api/v1/meteo/variables', undefined, options)
}

/** `variableCode` is a code from `/variables` (e.g. `AIR_TEMP`). */
export function fetchAvailability(
  variableCode: string,
  options: RequestOptions & { scope?: GeoScope } = {},
): Promise<ApiResult<AvailabilityOut>> {
  const params = new URLSearchParams({ variable: variableCode })
  appendScopeParams(params, options.scope)
  return request<AvailabilityOut>('/api/v1/meteo/availability', params, options)
}

export interface LayerQuery {
  variableCode: string
  /** UTC ISO 8601 timestamp, e.g. from utils/utcTime.ts. */
  at: string
  maxAgeSeconds: number
  scope?: GeoScope
}

export function fetchLayerObservations(
  query: LayerQuery,
  options: RequestOptions = {},
): Promise<ApiResult<LayerFeatureCollection>> {
  const params = new URLSearchParams()
  params.set('variable', query.variableCode)
  params.set('at', query.at)
  params.set('max_age_seconds', String(query.maxAgeSeconds))
  appendScopeParams(params, query.scope)
  return request<LayerFeatureCollection>('/api/v1/meteo/layers/observations', params, options)
}

export interface AvailabilityBucketsQuery {
  variableCode: string
  granularity: 'day' | 'hour'
  /** UTC ISO 8601 timestamps: half-open `[start, end)`. */
  start: string
  end: string
  scope?: GeoScope
}

export function fetchAvailabilityBuckets(
  query: AvailabilityBucketsQuery,
  options: RequestOptions = {},
): Promise<ApiResult<AvailabilityBucketsOut>> {
  const params = new URLSearchParams()
  params.set('variable', query.variableCode)
  params.set('granularity', query.granularity)
  params.set('start', query.start)
  params.set('end', query.end)
  appendScopeParams(params, query.scope)
  return request<AvailabilityBucketsOut>('/api/v1/meteo/availability/buckets', params, options)
}

export interface InstantAvailabilityQuery {
  variableCode: string
  /** UTC ISO 8601 timestamp. */
  at: string
  maxAgeSeconds: number
  scope?: GeoScope
}

export function fetchInstantAvailability(
  query: InstantAvailabilityQuery,
  options: RequestOptions = {},
): Promise<ApiResult<InstantAvailabilityOut>> {
  const params = new URLSearchParams()
  params.set('variable', query.variableCode)
  params.set('at', query.at)
  params.set('max_age_seconds', String(query.maxAgeSeconds))
  appendScopeParams(params, query.scope)
  return request<InstantAvailabilityOut>('/api/v1/meteo/availability/instant', params, options)
}

export interface StationObservationsQuery {
  variableCode: string
  /** UTC ISO 8601 timestamps: half-open `[start, end)`. */
  start: string
  end: string
  limit?: number
  offset?: number
}

export function fetchStationObservations(
  stationPkid: number,
  query: StationObservationsQuery,
  options: RequestOptions = {},
): Promise<ApiResult<ObservationSeriesOut>> {
  const params = new URLSearchParams()
  params.set('variable', query.variableCode)
  params.set('start', query.start)
  params.set('end', query.end)
  if (query.limit !== undefined) {
    params.set('limit', String(query.limit))
  }
  if (query.offset !== undefined) {
    params.set('offset', String(query.offset))
  }
  return request<ObservationSeriesOut>(`/api/v1/meteo/stations/${stationPkid}/observations`, params, options)
}
