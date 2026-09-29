import { useCallback, useEffect, useRef, useState } from 'react'

import { describeApiError, fetchStationObservations } from '../api/meteoClient'
import type { ObservationContext, ObservationOut } from '../types/meteo'
import { createLatestRequestGuard } from '../utils/latestRequest'
import { datetimeLocalToUtcIso, utcIsoToDatetimeLocal } from '../utils/utcTime'

/** Requests one page at a time (the backend's own default; see
 * backend/README.md) and keeps accumulating until either the series is
 * complete or `MAX_CHART_POINTS` is exceeded - never a silent partial
 * result presented as complete. */
const MAX_CHART_POINTS = 2000

export type StationObservationsStatus = 'idle' | 'loading' | 'loaded' | 'error' | 'too-many'

export interface StationObservationsController {
  fromInput: string
  toInput: string
  setFrom: (value: string) => void
  setTo: (value: string) => void
  /** Whether `load` would do anything right now (a valid, non-empty `[from, to)` range). */
  canLoad: boolean
  load: () => void
  status: StationObservationsStatus
  error: string | null
  observations: ObservationOut[]
  /** The `[start, end)` UTC range actually behind `observations` - distinct
   * from `fromInput`/`toInput`, which the user may have since changed
   * without pressing Load again. `null` before any successful load. */
  loadedRange: { start: string; end: string } | null
}

/**
 * `to` must be strictly *after* the inspected observation, even once
 * rounded to the `datetime-local` input's minute precision and read back
 * through `datetimeLocalToUtcIso` (which always reconstructs `:00`
 * seconds - see utils/utcTime.ts). Using the observation's own instant as
 * `to` would sit exactly on the API's exclusive `[start, end)` end
 * boundary and exclude it outright; truncating to the observation's own
 * minute (dropping any seconds/fractional seconds) and stepping to the
 * *next* whole minute guarantees `to` is later than the observation
 * regardless of its precision, and that this holds exactly after the
 * datetime-local round-trip (both sides already agree on `:00` seconds).
 */
function defaultRangeInputs(observedAtIso: string): { from: string; to: string } {
  const to = new Date(observedAtIso)
  to.setUTCSeconds(0, 0)
  to.setUTCMinutes(to.getUTCMinutes() + 1)
  const from = new Date(to.getTime() - 24 * 3600 * 1000)
  return { from: utcIsoToDatetimeLocal(from.toISOString()), to: utcIsoToDatetimeLocal(to.toISOString()) }
}

/**
 * Loads one station's observation history for the Details chart, over an
 * explicit `[From, To)` UTC range the user sets and applies with an
 * explicit action - never automatically, and never silently replacing an
 * already-loaded series just because the inputs changed.
 *
 * Uses the *inspected* station's own variable and context (from the
 * already-loaded layer feature that opened this detail), never Explore's
 * in-preparation filters, which may differ and may not even be applied yet
 * (see components/sidebar/MeteoStationDetail.tsx). Callers should mount a
 * fresh instance (e.g. via a React `key` on station/variable/context) when
 * the inspected station changes, rather than trying to reuse one across
 * different stations - that keeps "a response for the old station must
 * never overwrite the new one" a non-issue by construction, on top of the
 * ordinary same-station stale-response guard this hook still applies for
 * range changes.
 */
export function useStationObservations(
  stationPkid: number,
  variableCode: string,
  context: ObservationContext,
  observedAtIso: string,
): StationObservationsController {
  const initial = defaultRangeInputs(observedAtIso)
  const [fromInput, setFromInput] = useState(initial.from)
  const [toInput, setToInput] = useState(initial.to)
  const [status, setStatus] = useState<StationObservationsStatus>('idle')
  const [error, setError] = useState<string | null>(null)
  const [observations, setObservations] = useState<ObservationOut[]>([])
  const [loadedRange, setLoadedRange] = useState<{ start: string; end: string } | null>(null)

  const guard = useRef(createLatestRequestGuard()).current
  const abortRef = useRef<AbortController | null>(null)

  const fromIso = datetimeLocalToUtcIso(fromInput)
  const toIso = datetimeLocalToUtcIso(toInput)
  const canLoad = fromIso !== null && toIso !== null && fromIso < toIso

  const load = useCallback(() => {
    if (fromIso === null || toIso === null || !(fromIso < toIso)) {
      return
    }
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    const token = guard.start()
    setStatus('loading')
    setError(null)

    void (async () => {
      let offset = 0
      let accumulated: ObservationOut[] = []
      for (;;) {
        const result = await fetchStationObservations(
          stationPkid,
          { variableCode, start: fromIso, end: toIso, context, offset },
          { signal: controller.signal },
        )
        if (!guard.isCurrent(token)) {
          return
        }
        if (!result.ok) {
          if (result.error.kind === 'aborted') {
            return
          }
          setStatus('error')
          setError(describeApiError(result.error))
          return
        }
        accumulated = accumulated.concat(result.data.observations)
        if (accumulated.length > MAX_CHART_POINTS) {
          setStatus('too-many')
          setError(
            `This range has more than ${MAX_CHART_POINTS} observations (stopped after ${accumulated.length}) - ` +
              'narrow the From/To range and try again.',
          )
          return
        }
        if (!result.data.pagination.has_more) {
          setObservations(accumulated)
          setLoadedRange({ start: fromIso, end: toIso })
          setStatus('loaded')
          return
        }
        offset += result.data.pagination.returned
      }
    })()
  }, [stationPkid, variableCode, context, fromIso, toIso, guard])

  useEffect(() => {
    return () => {
      abortRef.current?.abort()
    }
  }, [])

  return {
    fromInput,
    toInput,
    setFrom: setFromInput,
    setTo: setToInput,
    canLoad,
    load,
    status,
    error,
    observations,
    loadedRange,
  }
}
