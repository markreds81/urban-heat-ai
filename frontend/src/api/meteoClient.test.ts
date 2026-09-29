import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  fetchAvailability, fetchAvailabilityBuckets, fetchInstantAvailability, fetchLayerObservations,
  fetchStationObservations, fetchVariables,
} from './meteoClient'
import type { ObservationContext } from '../types/meteo'

afterEach(() => {
  vi.unstubAllGlobals()
})

const CONTEXT: ObservationContext = {
  level_type: 103,
  level_value: 2000,
  level_type2: null,
  level_value2: null,
  timerange: [254, 0, 0],
}

describe('fetchVariables: network and HTTP failure handling', () => {
  it('reports a network error distinctly, without throwing', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    const result = await fetchVariables()
    expect(result.ok).toBe(false)
    if (!result.ok) {
      expect(result.error.kind).toBe('network')
    }
  })

  it('reports an aborted request distinctly from a real error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new DOMException('aborted', 'AbortError')))
    const result = await fetchVariables()
    expect(result.ok).toBe(false)
    if (!result.ok) {
      expect(result.error.kind).toBe('aborted')
    }
  })

  it('surfaces this backend\'s plain-string error detail (NotFoundError/ValidationError)', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "unknown variable code 'B99999'" }), { status: 422 })),
    )
    const result = await fetchVariables()
    expect(result.ok).toBe(false)
    if (!result.ok && result.error.kind === 'http') {
      expect(result.error.status).toBe(422)
      expect(result.error.detail).toBe("unknown variable code 'B99999'")
    } else {
      throw new Error('expected an http error')
    }
  })

  it('handles FastAPI\'s own structured validation error shape (a list, not a string)', async () => {
    const body = { detail: [{ type: 'greater_than_equal', loc: ['query', 'max_age_seconds'], msg: 'Input should be >= 0' }] }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 422 })))
    const result = await fetchVariables()
    expect(result.ok).toBe(false)
    if (!result.ok && result.error.kind === 'http') {
      expect(result.error.detail).toContain('Input should be >= 0')
    } else {
      throw new Error('expected an http error')
    }
  })

  it('falls back to a generic message when the error body is not JSON', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('not json', { status: 503 })))
    const result = await fetchVariables()
    expect(result.ok).toBe(false)
    if (!result.ok && result.error.kind === 'http') {
      expect(result.error.status).toBe(503)
      expect(result.error.detail).toContain('503')
    } else {
      throw new Error('expected an http error')
    }
  })
})

describe('fetchVariables: body read/decode failures on an otherwise-successful response', () => {
  it('reports an invalid_response error for a 200 with a malformed JSON body, instead of rejecting', async () => {
    // A real Response: .json() genuinely throws a SyntaxError on this body,
    // exercising the actual JSON decoder, not a mocked failure.
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('not valid json{', { status: 200 })))

    // The bug this guards against: response.json() rejecting outside any
    // try/catch would make this call itself reject, not resolve to an
    // ApiResult; every caller in useMeteoLayer.ts only attaches `.then()`,
    // so that rejection would surface as an unhandled rejection while the
    // panel stays stuck in "loading" forever.
    await expect(fetchVariables()).resolves.toBeDefined()

    const result = await fetchVariables()
    expect(result.ok).toBe(false)
    if (!result.ok) {
      expect(result.error.kind).toBe('invalid_response')
    }
  })

  it('recognizes an abort that happens while the body is still being read, not just around fetch()', async () => {
    // fetch() itself resolved (status line arrived); the body stream is
    // then aborted mid-read, which is exactly what response.json()
    // rejecting with an AbortError represents.
    const abortedDuringRead = {
      ok: true,
      status: 200,
      json: () => Promise.reject(new DOMException('aborted', 'AbortError')),
    } as unknown as Response
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(abortedDuringRead))

    const result = await fetchVariables()
    expect(result).toEqual({ ok: false, error: { kind: 'aborted' } })
  })

  it('recognizes an abort while reading an HTTP error response\'s body the same way', async () => {
    const abortedDuringErrorRead = {
      ok: false,
      status: 422,
      json: () => Promise.reject(new DOMException('aborted', 'AbortError')),
    } as unknown as Response
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(abortedDuringErrorRead))

    const result = await fetchVariables()
    expect(result).toEqual({ ok: false, error: { kind: 'aborted' } })
  })
})

describe('fetchVariables: success', () => {
  it('passes through the parsed response unchanged (value/unit preservation)', async () => {
    const body = { variables: [{ pkid: 1, code: 'B12101', wmo_fxy: '012101', name: 'Temperature/air temperature', unit: { pkid: 1, code: 'K', name: 'kelvin', wmo_uri: null } }] }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 200 })))
    const result = await fetchVariables()
    expect(result).toEqual({ ok: true, data: body })
  })
})

describe('fetchLayerObservations: request construction', () => {
  it('builds the query string with URLSearchParams, including every context field explicitly', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ type: 'FeatureCollection', features: [], meta: {} }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await fetchLayerObservations({ variableCode: 'B12101', at: '2026-08-07T23:55:00Z', maxAgeSeconds: 3600, context: CONTEXT })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [requestedUrl] = fetchMock.mock.calls[0] as [URL, unknown]
    const params = new URL(requestedUrl).searchParams
    expect(params.get('variable')).toBe('B12101')
    expect(params.get('at')).toBe('2026-08-07T23:55:00Z')
    expect(params.get('max_age_seconds')).toBe('3600')
    expect(params.get('level_type')).toBe('103')
    expect(params.get('level_type2')).toBe('null')
    expect(params.get('timerange')).toBe('254,0,0')
  })

  it('omits bbox entirely when no scope is given, and sends it joined by commas when given', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ type: 'FeatureCollection', features: [], meta: {} }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await fetchLayerObservations({ variableCode: 'B12101', at: '2026-08-07T23:55:00Z', maxAgeSeconds: 3600, context: CONTEXT })
    expect(new URL(fetchMock.mock.calls[0]![0] as URL).searchParams.has('bbox')).toBe(false)

    await fetchLayerObservations({
      variableCode: 'B12101', at: '2026-08-07T23:55:00Z', maxAgeSeconds: 3600, context: CONTEXT,
      scope: { bbox: [11, 43, 12, 44] },
    })
    expect(new URL(fetchMock.mock.calls[1]![0] as URL).searchParams.get('bbox')).toBe('11,43,12,44')
  })
})

describe('fetchAvailability: request construction', () => {
  it('sends bbox only when a scope is given', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ variable: {}, filters: {}, contexts: [] }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await fetchAvailability('B12101', { scope: { bbox: [11, 43, 12, 44] } })
    const params = new URL(fetchMock.mock.calls[0]![0] as URL).searchParams
    expect(params.get('variable')).toBe('B12101')
    expect(params.get('bbox')).toBe('11,43,12,44')
  })
})

describe('fetchAvailabilityBuckets: request construction', () => {
  it('builds granularity/range/context/scope query params', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ variable: {}, context: {}, granularity: 'day', start: '', end: '', scope: {}, buckets: [] }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await fetchAvailabilityBuckets({
      variableCode: 'B12101', granularity: 'day', start: '2026-08-01T00:00:00Z', end: '2026-08-08T00:00:00Z',
      context: CONTEXT, scope: { bbox: [11, 43, 12, 44] },
    })

    const params = new URL(fetchMock.mock.calls[0]![0] as URL).searchParams
    expect(params.get('granularity')).toBe('day')
    expect(params.get('start')).toBe('2026-08-01T00:00:00Z')
    expect(params.get('end')).toBe('2026-08-08T00:00:00Z')
    expect(params.get('bbox')).toBe('11,43,12,44')
    expect(params.get('level_value')).toBe('2000')
  })
})

describe('fetchInstantAvailability: request construction', () => {
  it('builds at/max_age_seconds/context query params', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ variable: {}, at: '', max_age_seconds: 0, context: {}, scope: {}, exact_station_count: 0, window_station_count: 0 }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await fetchInstantAvailability({
      variableCode: 'B12101', at: '2026-08-07T23:55:00Z', maxAgeSeconds: 900, context: CONTEXT,
    })

    const params = new URL(fetchMock.mock.calls[0]![0] as URL).searchParams
    expect(params.get('at')).toBe('2026-08-07T23:55:00Z')
    expect(params.get('max_age_seconds')).toBe('900')
    expect(params.has('bbox')).toBe(false)
  })
})

describe('fetchStationObservations: request construction', () => {
  it('builds start/end/context/pagination query params', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ station: {}, variable: {}, start: '', end: '', pagination: {}, observations: [] }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await fetchStationObservations(7, {
      variableCode: 'B12101', start: '2026-08-01T00:00:00Z', end: '2026-08-02T00:00:00Z',
      context: CONTEXT, limit: 500, offset: 0,
    })

    const [requestedUrl] = fetchMock.mock.calls[0] as [URL, unknown]
    expect(new URL(requestedUrl).pathname).toBe('/api/v1/meteo/stations/7/observations')
    const params = new URL(requestedUrl).searchParams
    expect(params.get('start')).toBe('2026-08-01T00:00:00Z')
    expect(params.get('end')).toBe('2026-08-02T00:00:00Z')
    expect(params.get('limit')).toBe('500')
    expect(params.get('offset')).toBe('0')
  })
})
