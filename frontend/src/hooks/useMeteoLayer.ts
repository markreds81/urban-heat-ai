import { useCallback, useEffect, useMemo, useReducer, useRef } from 'react'

import { describeApiError, fetchAvailability, fetchLayerObservations, fetchVariables } from '../api/meteoClient'
import type { MapContext } from '../map/createMap'
import { applyMeteoFeatures, setMeteoSelectionStyle } from '../map/meteoLayer'
import { clearRadiusOutline, showRadiusOutline } from '../map/radiusLayer'
import type { BoundingBox4326 } from '../types/aoi'
import type { LayerFeature } from '../types/meteo'
import type { MaxAgePresetKey } from '../utils/maxAgePresets'
import { colorForValue, computeValueRange, type ValueRange } from '../utils/valueScale'
import { createLatestRequestGuard } from '../utils/latestRequest'
import { datetimeLocalToUtcIso } from '../utils/utcTime'
import type { MapSelectionController } from './useMapSelection'
import type { EffectiveScope, MeteoState, ScopeMode } from './meteoReducer'
import {
  canLoadLayer,
  hasUnappliedChanges,
  initialMeteoState,
  isScopeUsable,
  isStationLoaded,
  layerScopeFromResponse,
  meteoReducer,
  resolveScope,
  toGeoScope,
} from './meteoReducer'

export interface MeteoLayerController {
  state: MeteoState
  /** The geographic scope actually usable right now, from `state.scopeMode`
   * reconciled against whether an AOI currently exists and whether the
   * typed radius is valid (see `meteoReducer.ts`, `resolveScope`) - read
   * this instead of `state.scopeMode` alone to know whether the selected
   * scope is actually usable this render. */
  effectiveScope: EffectiveScope
  /** The selected station's feature from the applied load (EPSG:4326). */
  selectedStation: LayerFeature | null
  valueRange: ValueRange | null
  canLoadLayer: boolean
  hasUnappliedChanges: boolean
  selectVariable: (code: string) => void
  setAt: (value: string) => void
  setMaxAgeSeconds: (value: string) => void
  selectMaxAgePreset: (key: MaxAgePresetKey) => void
  selectScopeMode: (mode: ScopeMode) => void
  /** "Around Arezzo" radius input, in kilometres, as typed. */
  setRadiusKm: (value: string) => void
  setLayerVisible: (visible: boolean) => void
  loadLayer: () => void
  retryVariables: () => void
  retryAvailability: () => void
}

/**
 * Fetches variables/availability/the observations layer and drives the
 * meteo vector layer on an already-created map (see useGisMap). Business
 * rules live in the pure `meteoReducer`; this hook only performs the async
 * calls and OpenLayers side effects around it.
 *
 * `mapSelection` is the shared "what is being inspected" state (see
 * useMapSelection.ts); this hook never manages station selection itself,
 * only reacts to it and closes it when the selected station stops being
 * loaded.
 *
 * `aoiBoundingBox` is the current Area Of Interest's bounding box (`null`
 * when none is drawn) - owned by `useAoiMap`, passed through here only to
 * resolve the geographic scope (`meteoReducer.ts`, `resolveScope`); this
 * hook never manages AOI state itself.
 */
export function useMeteoLayer(
  context: MapContext | null,
  mapSelection: MapSelectionController,
  aoiBoundingBox: BoundingBox4326 | null,
): MeteoLayerController {
  const [state, dispatch] = useReducer(meteoReducer, initialMeteoState)
  // resolveScope returns a new object every render even when its inputs
  // haven't changed - memoizing on its JSON gives a reference that only
  // actually changes when the resolved scope's content does, so effects/
  // callbacks below can honestly depend on `effectiveScope` itself.
  const rawEffectiveScope = resolveScope(state.scopeMode, aoiBoundingBox, state.radiusKmInput)
  const effectiveScopeKey = JSON.stringify(rawEffectiveScope)
  const effectiveScope = useMemo(() => rawEffectiveScope, [effectiveScopeKey])

  const layerGuard = useRef(createLatestRequestGuard()).current
  const availabilityGuard = useRef(createLatestRequestGuard()).current
  const layerAbortRef = useRef<AbortController | null>(null)
  const availabilityAbortRef = useRef<AbortController | null>(null)

  // Always-current ref: `loadLayer`'s async `.then()` callback below must
  // read whatever is selected *when the response arrives*, not whatever
  // was selected when the request was sent - `mapSelection` itself would
  // otherwise be a stale closure over the selection at call time (the
  // user may have selected an AOI, or a different station, while the
  // request was in flight). Updated in an effect, not during render, so
  // render itself stays pure (mirrors hooks/useAoiMap.ts's same pattern).
  const mapSelectionRef = useRef(mapSelection)
  useEffect(() => {
    mapSelectionRef.current = mapSelection
  })

  const retryVariables = useCallback(() => {
    dispatch({ type: 'variablesLoading' })
    void fetchVariables().then((result) => {
      if (result.ok) {
        dispatch({ type: 'variablesLoaded', variables: result.data.variables })
      } else if (result.error.kind !== 'aborted') {
        dispatch({ type: 'variablesFailed', message: describeApiError(result.error) })
      }
    })
  }, [])

  // Load the variable list once, on mount (retryVariables has no reactive
  // dependencies of its own).
  useEffect(() => {
    retryVariables()
  }, [retryVariables])

  const loadAvailability = useCallback(
    (code: string, scope: EffectiveScope) => {
      availabilityAbortRef.current?.abort()
      // Always bump the guard, whether or not a request actually follows -
      // this invalidates any earlier in-flight request the instant scope
      // becomes unusable (e.g. the AOI was just deleted), so a late
      // response fetched under the old scope or for a previously selected
      // variable can never repopulate the availability (same rule as
      // hooks/useAvailabilityCalendar.ts's `scopeUsable`).
      const token = availabilityGuard.start()
      if (!isScopeUsable(scope)) {
        availabilityAbortRef.current = null
        dispatch({ type: 'availabilityUnavailable' })
        return
      }
      const controller = new AbortController()
      availabilityAbortRef.current = controller
      dispatch({ type: 'availabilityLoading' })
      void fetchAvailability(code, {
        signal: controller.signal,
        scope: toGeoScope(scope),
      }).then((result) => {
        if (!availabilityGuard.isCurrent(token)) {
          return
        }
        if (result.ok) {
          dispatch({ type: 'availabilityLoaded', availability: result.data })
        } else if (result.error.kind !== 'aborted') {
          dispatch({ type: 'availabilityFailed', message: describeApiError(result.error) })
        }
      })
    },
    [availabilityGuard],
  )

  const retryAvailability = useCallback(() => {
    if (state.selectedVariableCode) {
      loadAvailability(state.selectedVariableCode, effectiveScope)
    }
  }, [state.selectedVariableCode, effectiveScope, loadAvailability])

  // Availability follows the selected variable and the geographic scope
  // automatically ("availability and the layer must use the same scope") -
  // whether the variable selection came from the user or the initial
  // auto-pick, and whether the scope came from switching modes or from the
  // AOI itself changing (redrawn/deleted) while scoped to it.
  useEffect(() => {
    if (state.selectedVariableCode) {
      loadAvailability(state.selectedVariableCode, effectiveScope)
    }
  }, [state.selectedVariableCode, effectiveScope, loadAvailability])

  const selectVariable = useCallback(
    (code: string) => {
      // A layer response still in flight for the previous variable must not
      // land after the switch: cancel it and invalidate its token. The map
      // keeps the last applied layer, flagged as "Changes not applied".
      layerAbortRef.current?.abort()
      layerAbortRef.current = null
      layerGuard.start()
      dispatch({ type: 'selectVariable', code })
    },
    [layerGuard],
  )

  const setAt = useCallback((value: string) => {
    dispatch({ type: 'setAt', value })
  }, [])

  const setMaxAgeSeconds = useCallback((value: string) => {
    dispatch({ type: 'setMaxAgeSeconds', value })
  }, [])

  const selectMaxAgePreset = useCallback((key: MaxAgePresetKey) => {
    dispatch({ type: 'selectMaxAgePreset', key })
  }, [])

  const selectScopeMode = useCallback((mode: ScopeMode) => {
    dispatch({ type: 'setScopeMode', mode })
  }, [])

  const setRadiusKm = useCallback((value: string) => {
    dispatch({ type: 'setRadiusKm', value })
  }, [])

  const setLayerVisible = useCallback((visible: boolean) => {
    dispatch({ type: 'setLayerVisible', visible })
  }, [])

  // Background layer visibility mirrors state onto the OpenLayers layer.
  // The radius outline describes this layer's scope, so it follows it.
  useEffect(() => {
    context?.meteoLayer.setVisible(state.isLayerVisible)
    context?.radiusLayer.setVisible(state.isLayerVisible)
  }, [context, state.isLayerVisible])

  // The outline shows the scope of the *applied* layer (from the response
  // echo), never the radius being typed: it changes only after a successful
  // load, together with the points it describes. The view is never moved.
  // `appliedScope` is a new object only when a load succeeds.
  const appliedScope = state.appliedQuery?.scope ?? null
  useEffect(() => {
    if (!context) {
      return
    }
    if (appliedScope?.kind === 'radius') {
      showRadiusOutline(context.radiusSource, appliedScope.center, appliedScope.radiusKm)
    } else {
      clearRadiusOutline(context.radiusSource)
    }
  }, [context, appliedScope])

  const selectedStation = useMemo(() => {
    if (mapSelection.selected?.kind !== 'station') {
      return null
    }
    const pkid = mapSelection.selected.pkid
    return state.loadedFeatures.find((feature) => feature.properties.station_pkid === pkid) ?? null
  }, [mapSelection.selected, state.loadedFeatures])

  // A circular quantity (wind direction) gets no linear colour scale: 359°
  // and 1° are neighbours, not opposite ends of a range.
  const isCircular = state.appliedQuery?.isCircular ?? false
  const valueRange = useMemo(
    () => (isCircular ? null : computeValueRange(state.loadedFeatures.map((feature) => feature.properties.value))),
    [state.loadedFeatures, isCircular],
  )

  // Keeps the visual highlight in sync with the shared selection and with
  // the currently loaded features (e.g. re-pointing at the right colour
  // after a reload).
  useEffect(() => {
    if (!context) {
      return
    }
    const pkid = mapSelection.selected?.kind === 'station' ? mapSelection.selected.pkid : null
    setMeteoSelectionStyle(context.meteoSource, pkid, (value) => colorForValue(value, valueRange))
  }, [context, mapSelection.selected, valueRange])

  const loadLayer = useCallback(() => {
    const scope = effectiveScope
    if (!context || !canLoadLayer(state, scope) || state.selectedVariableCode === null || !isScopeUsable(scope)) {
      return
    }
    const atIso = datetimeLocalToUtcIso(state.atInput)
    if (atIso === null) {
      return
    }
    const maxAgeSeconds = Number(state.maxAgeSecondsInput)
    const variableCode = state.selectedVariableCode

    layerAbortRef.current?.abort()
    const controller = new AbortController()
    layerAbortRef.current = controller
    const token = layerGuard.start()
    dispatch({ type: 'layerLoading' })

    void fetchLayerObservations(
      { variableCode, at: atIso, maxAgeSeconds, scope: toGeoScope(scope) },
      { signal: controller.signal },
    ).then((result) => {
      if (!layerGuard.isCurrent(token)) {
        return
      }
      if (!result.ok) {
        if (result.error.kind === 'aborted') {
          return
        }
        dispatch({ type: 'layerFailed', message: describeApiError(result.error) })
        return
      }
      const collection = result.data
      const range = collection.meta.variable.is_circular
        ? null
        : computeValueRange(collection.features.map((feature) => feature.properties.value))
      applyMeteoFeatures(context.meteoSource, collection, (value) => colorForValue(value, range))

      // Read the *current* selection (via the ref, not the `mapSelection`
      // captured when this request started - see mapSelectionRef above):
      // - an AOI selected in the meantime is left alone entirely;
      // - a station selected in the meantime (even a different one from
      //   whichever was selected when this request started) is kept if
      //   it is present in this load;
      // - the detail is closed only if the *currently* selected station
      //   is not present in this load;
      // - a selection the user closed while waiting (null) is never
      //   restored - there is nothing to compare, so nothing happens.
      const currentSelection = mapSelectionRef.current
      if (
        currentSelection.selected?.kind === 'station' &&
        !isStationLoaded(collection.features, currentSelection.selected.pkid)
      ) {
        currentSelection.select(null)
      }

      dispatch({
        type: 'layerLoaded',
        features: collection.features,
        appliedQuery: {
          // Described from the response's own meta, i.e. what the backend
          // actually applied - never from the current selector state.
          variableCode: collection.meta.variable.code,
          variableDisplayName: collection.meta.variable.display_name,
          unit: collection.meta.variable.unit,
          isCircular: collection.meta.variable.is_circular,
          at: collection.meta.at,
          maxAgeSeconds: collection.meta.max_age_seconds,
          scope: layerScopeFromResponse(collection.meta.scope),
        },
      })
    })
  }, [context, state, layerGuard, effectiveScope])

  // Cancel any in-flight requests when the panel goes away.
  useEffect(() => {
    return () => {
      layerAbortRef.current?.abort()
      availabilityAbortRef.current?.abort()
    }
  }, [])

  return {
    state,
    effectiveScope,
    selectedStation,
    valueRange,
    canLoadLayer: canLoadLayer(state, effectiveScope),
    hasUnappliedChanges: hasUnappliedChanges(state, effectiveScope),
    selectVariable,
    setAt,
    setMaxAgeSeconds,
    selectMaxAgePreset,
    selectScopeMode,
    setRadiusKm,
    setLayerVisible,
    loadLayer,
    retryVariables,
    retryAvailability,
  }
}
