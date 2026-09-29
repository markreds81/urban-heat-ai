// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ObservationContext } from '../types/meteo'
import { useStationObservations } from './useStationObservations'

vi.mock('../api/meteoClient', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/meteoClient')>()
  return { ...actual, fetchStationObservations: vi.fn() }
})

import { fetchStationObservations } from '../api/meteoClient'

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

const CONTEXT: ObservationContext = {
  level_type: 103, level_value: 2000, level_type2: null, level_value2: null, timerange: [254, 0, 0],
}

function emptyPage(start: string, end: string) {
  return {
    ok: true as const,
    data: {
      station: { pkid: 1, display_name: 'Station A', source: 'meteohub', network: 'sir-toscana' },
      variable: { pkid: 1, code: 'B12101', name: null, unit_code: 'K', unit_name: 'kelvin' },
      start, end,
      pagination: { limit: 500, offset: 0, returned: 0, has_more: false },
      observations: [],
    },
  }
}

describe('useStationObservations: default range includes the inspected observation', () => {
  it('sets "To" to the next whole minute after an observation exactly on a minute boundary', () => {
    const { result } = renderHook(() => useStationObservations(1, 'B12101', CONTEXT, '2026-08-07T23:55:00.000Z'))
    expect(result.current.toInput).toBe('2026-08-07T23:56')
    expect(result.current.fromInput).toBe('2026-08-06T23:56')
  })

  it('rounds up (never down) when the observation has non-zero seconds', () => {
    const { result } = renderHook(() => useStationObservations(1, 'B12101', CONTEXT, '2026-08-07T23:55:30Z'))
    expect(result.current.toInput).toBe('2026-08-07T23:56')
  })

  it('rounds up when the observation has fractional seconds right at the edge of a minute', () => {
    const { result } = renderHook(() => useStationObservations(1, 'B12101', CONTEXT, '2026-08-07T23:55:59.999Z'))
    expect(result.current.toInput).toBe('2026-08-07T23:56')
  })

  it('actually requests an end strictly after the observation once loaded, for all three precisions above', async () => {
    for (const observedAt of ['2026-08-07T23:55:00.000Z', '2026-08-07T23:55:30Z', '2026-08-07T23:55:59.999Z']) {
      vi.mocked(fetchStationObservations).mockImplementation(async (_pkid, query) => emptyPage(query.start, query.end))
      const { result } = renderHook(() => useStationObservations(1, 'B12101', CONTEXT, observedAt))
      await act(async () => result.current.load())
      const [, query] = vi.mocked(fetchStationObservations).mock.calls[0]!
      expect(new Date(query.end) > new Date(observedAt)).toBe(true)
      expect(query.end).toBe('2026-08-07T23:56:00Z')
      vi.clearAllMocks()
      cleanup()
    }
  })
})
