import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import {
  describeApiError, fetchAvailabilityBuckets, fetchInstantAvailability, type GeoScope,
} from '../api/meteoClient'
import type { InstantAvailabilityOut, ObservationContext, TimeBucketOut } from '../types/meteo'
import { createLatestRequestGuard } from '../utils/latestRequest'
import {
  datetimeLocalToUtcIso, shiftUtcMonth, utcDayEndIso, utcDayStartIso, utcIsoToDatetimeLocal,
  utcMonthEndIso, utcMonthOf, utcMonthStartIso, type UtcMonth,
} from '../utils/utcTime'
import { useFetchState } from './asyncFetchState'
import type { EffectiveScope, LoadStatus } from './meteoReducer'

export interface AvailabilityCalendarController {
  visibleMonth: UtcMonth
  goToPreviousMonth: () => void
  goToNextMonth: () => void
  dailyBuckets: TimeBucketOut[]
  dailyStatus: LoadStatus
  dailyError: string | null

  /** UTC `YYYY-MM-DD`, or `null` before any day is picked. */
  selectedDay: string | null
  selectDay: (dateKey: string) => void
  hourlyBuckets: TimeBucketOut[]
  hourlyStatus: LoadStatus
  hourlyError: string | null

  /** Sets the reference instant (`onSelectAt`) to this bucket's start -
   * never loads the layer itself, see MeteoLayerSection.tsx. */
  selectHour: (bucket: TimeBucketOut) => void

  instant: InstantAvailabilityOut | null
  instantStatus: LoadStatus
  instantError: string | null
}

function scopeParam(scope: EffectiveScope): GeoScope | undefined {
  return scope.kind === 'aoi' ? { bbox: scope.bbox } : undefined
}

/**
 * Backs the Explore "Data availability" section: a navigable calendar of
 * daily station/observation counts for the displayed month, an hour grid
 * for whichever day is selected, and a summary of the currently selected
 * instant (exact vs. within-tolerance station counts) - all computed in the
 * database (see backend/README.md, "Temporal availability"), never by
 * downloading observations to count client-side.
 *
 * This reacts to the *in-preparation* selection (`atInput`,
 * `maxAgeSecondsInput`, `context`, `scope`), not the applied layer - it is
 * meant to help pick a good instant/tolerance *before* loading, and must
 * keep working (and reflect AOI redraws/deletions immediately) independent
 * of whether the layer has ever been loaded. Selecting an hour only moves
 * the reference instant (`onSelectAt`, wired to `controller.setAt`); it
 * never loads the layer itself - that stays an explicit, separate action.
 */
export function useAvailabilityCalendar(params: {
  variableCode: string | null
  context: ObservationContext | null
  /** `datetime-local` input value (see utils/utcTime.ts). */
  atInput: string
  maxAgeSecondsInput: string
  scope: EffectiveScope
  onSelectAt: (datetimeLocalValue: string) => void
}): AvailabilityCalendarController {
  const { variableCode, atInput, maxAgeSecondsInput, onSelectAt } = params

  // `context`/`scope` are new object literals every render even when their
  // *content* is unchanged (see meteoReducer.ts's `resolveScope` and
  // `selectedContextOf`) - memoizing on their JSON gives every callback
  // below a reference that only actually changes when the content does.
  const contextKey = params.context ? JSON.stringify(params.context) : null
  const context = useMemo(() => params.context, [contextKey])
  const scopeKey = JSON.stringify(params.scope)
  const scope = useMemo(() => params.scope, [scopeKey])
  // `'aoi-missing'` means "Area of interest" is the selected mode but there
  // is currently no AOI to scope to - never silently fall back to the whole
  // network here: no request must go out at all until the user draws one
  // or switches back to "Entire network" explicitly (see MeteoLayerSection's
  // GeoScopeSelect, and the identical rule in hooks/useMeteoLayer.ts's own
  // `loadAvailability`).
  const scopeUsable = scope.kind !== 'aoi-missing'

  const [visibleMonth, setVisibleMonth] = useState<UtcMonth>(() => utcMonthOf())
  const [selectedDay, setSelectedDay] = useState<string | null>(null)

  // `atInput` is still empty on the very first render (it is filled in
  // asynchronously once availability loads - see meteoReducer.ts), so the
  // initial state above can only default to today. Once a real instant
  // does arrive, snap the calendar to its month - but only the first time,
  // so this never yanks the view away from wherever the user has since
  // navigated to (same "don't override a manual choice" reasoning as
  // meteoReducer.ts's `atManuallySet`).
  const hasSyncedInitialMonth = useRef(false)
  useEffect(() => {
    if (hasSyncedInitialMonth.current) {
      return
    }
    const atIso = datetimeLocalToUtcIso(atInput)
    if (atIso !== null) {
      hasSyncedInitialMonth.current = true
      setVisibleMonth(utcMonthOf(new Date(atIso)))
    }
  }, [atInput])

  const goToPreviousMonth = useCallback(() => {
    setVisibleMonth((month) => shiftUtcMonth(month, -1))
    setSelectedDay(null)
  }, [])

  const goToNextMonth = useCallback(() => {
    setVisibleMonth((month) => shiftUtcMonth(month, 1))
    setSelectedDay(null)
  }, [])

  const selectDay = useCallback((dateKey: string) => setSelectedDay(dateKey), [])

  const selectHour = useCallback(
    (bucket: TimeBucketOut) => onSelectAt(utcIsoToDatetimeLocal(bucket.start)),
    [onSelectAt],
  )

  // -- daily buckets, for the visible month --------------------------------

  const [daily, dispatchDaily] = useFetchState<TimeBucketOut[]>([])
  const dailyGuard = useRef(createLatestRequestGuard()).current
  const dailyReady = variableCode !== null && context !== null && scopeUsable

  const loadDaily = useCallback(() => {
    // Always bump the guard, whether or not a request actually follows -
    // this invalidates any earlier in-flight request the moment scope
    // becomes unusable (e.g. the AOI was just deleted), so a late response
    // fetched under the old scope can never repopulate the UI (see
    // `scopeUsable` above and its call sites in this file).
    const token = dailyGuard.start()
    if (!variableCode || !context || !scopeUsable) {
      return undefined
    }
    const controller = new AbortController()
    dispatchDaily({ type: 'loading' })
    void fetchAvailabilityBuckets(
      {
        variableCode, granularity: 'day',
        start: utcMonthStartIso(visibleMonth), end: utcMonthEndIso(visibleMonth),
        context, scope: scopeParam(scope),
      },
      { signal: controller.signal },
    ).then((result) => {
      if (!dailyGuard.isCurrent(token)) {
        return
      }
      if (result.ok) {
        dispatchDaily({ type: 'loaded', data: result.data.buckets })
      } else if (result.error.kind !== 'aborted') {
        dispatchDaily({ type: 'failed', message: describeApiError(result.error) })
      }
    })
    return controller
  }, [variableCode, context, visibleMonth, scope, scopeUsable, dailyGuard, dispatchDaily])

  useEffect(() => {
    const controller = loadDaily()
    return () => controller?.abort()
  }, [loadDaily])

  // -- hourly buckets, for the selected day ---------------------------------

  const [hourly, dispatchHourly] = useFetchState<TimeBucketOut[]>([])
  const hourlyGuard = useRef(createLatestRequestGuard()).current
  const hourlyReady = variableCode !== null && context !== null && selectedDay !== null && scopeUsable

  const loadHourly = useCallback(() => {
    const token = hourlyGuard.start()
    if (!variableCode || !context || !selectedDay || !scopeUsable) {
      return undefined
    }
    const controller = new AbortController()
    dispatchHourly({ type: 'loading' })
    void fetchAvailabilityBuckets(
      {
        variableCode, granularity: 'hour',
        start: utcDayStartIso(selectedDay), end: utcDayEndIso(selectedDay),
        context, scope: scopeParam(scope),
      },
      { signal: controller.signal },
    ).then((result) => {
      if (!hourlyGuard.isCurrent(token)) {
        return
      }
      if (result.ok) {
        dispatchHourly({ type: 'loaded', data: result.data.buckets })
      } else if (result.error.kind !== 'aborted') {
        dispatchHourly({ type: 'failed', message: describeApiError(result.error) })
      }
    })
    return controller
  }, [variableCode, context, selectedDay, scope, scopeUsable, hourlyGuard, dispatchHourly])

  useEffect(() => {
    const controller = loadHourly()
    return () => controller?.abort()
  }, [loadHourly])

  // -- instant summary, for the current in-preparation at/tolerance -------

  const [instant, dispatchInstant] = useFetchState<InstantAvailabilityOut | null>(null)
  const instantGuard = useRef(createLatestRequestGuard()).current

  const atIso = datetimeLocalToUtcIso(atInput)
  const maxAgeSeconds = Number(maxAgeSecondsInput)
  const hasValidMaxAge = maxAgeSecondsInput.trim() !== '' && Number.isFinite(maxAgeSeconds) && maxAgeSeconds >= 0
  const instantReady = variableCode !== null && context !== null && atIso !== null && hasValidMaxAge && scopeUsable

  const loadInstant = useCallback(() => {
    const token = instantGuard.start()
    if (!variableCode || !context || atIso === null || !hasValidMaxAge || !scopeUsable) {
      return undefined
    }
    const controller = new AbortController()
    dispatchInstant({ type: 'loading' })
    void fetchInstantAvailability(
      { variableCode, at: atIso, maxAgeSeconds, context, scope: scopeParam(scope) },
      { signal: controller.signal },
    ).then((result) => {
      if (!instantGuard.isCurrent(token)) {
        return
      }
      if (result.ok) {
        dispatchInstant({ type: 'loaded', data: result.data })
      } else if (result.error.kind !== 'aborted') {
        dispatchInstant({ type: 'failed', message: describeApiError(result.error) })
      }
    })
    return controller
  }, [variableCode, context, atIso, maxAgeSeconds, hasValidMaxAge, scope, scopeUsable, instantGuard, dispatchInstant])

  useEffect(() => {
    const controller = loadInstant()
    return () => controller?.abort()
  }, [loadInstant])

  return {
    visibleMonth,
    goToPreviousMonth,
    goToNextMonth,
    dailyBuckets: dailyReady ? daily.data : [],
    dailyStatus: dailyReady ? daily.status : 'idle',
    dailyError: dailyReady ? daily.error : null,
    selectedDay,
    selectDay,
    hourlyBuckets: hourlyReady ? hourly.data : [],
    hourlyStatus: hourlyReady ? hourly.status : 'idle',
    hourlyError: hourlyReady ? hourly.error : null,
    selectHour,
    instant: instantReady ? instant.data : null,
    instantStatus: instantReady ? instant.status : 'idle',
    instantError: instantReady ? instant.error : null,
  }
}
