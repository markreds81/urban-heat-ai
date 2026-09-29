import { useCallback, useEffect, useMemo, useReducer, useRef } from 'react'

import type { ApiError } from '../api/meteoClient'
import { fetchAvailability, fetchLayerObservations, fetchVariables } from '../api/meteoClient'
import type { MapContext } from '../map/createMap'
import { applyMeteoFeatures, setMeteoSelectionStyle } from '../map/meteoLayer'
import type { LayerFeatureProperties, VariableOut } from '../types/meteo'
import type { MaxAgePresetKey } from '../utils/maxAgePresets'
import { colorForValue, computeValueRange, type ValueRange } from '../utils/valueScale'
import { createLatestRequestGuard } from '../utils/latestRequest'
import { datetimeLocalToUtcIso } from '../utils/utcTime'
import type { MapSelectionController } from './useMapSelection'
import type { MeteoState } from './meteoReducer'
import {
  canLoadLayer,
  hasUnappliedChanges,
  initialMeteoState,
  isStationLoaded,
  meteoReducer,
  selectedContextOf,
} from './meteoReducer'

export interface MeteoLayerController {
  state: MeteoState
  selectedStation: LayerFeatureProperties | null
  valueRange: ValueRange | null
  canLoadLayer: boolean
  hasUnappliedChanges: boolean
  selectVariable: (code: string) => void
  selectContext: (key: string) => void
  setAt: (value: string) => void
  setMaxAgeSeconds: (value: string) => void
  selectMaxAgePreset: (key: MaxAgePresetKey) => void
  setLayerVisible: (visible: boolean) => void
  loadLayer: () => void
  retryVariables: () => void
  retryAvailability: () => void
}

function describeApiError(error: ApiError): string {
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
 */
export function useMeteoLayer(context: MapContext | null, mapSelection: MapSelectionController): MeteoLayerController {
  const [state, dispatch] = useReducer(meteoReducer, initialMeteoState)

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
    (code: string) => {
      availabilityAbortRef.current?.abort()
      const controller = new AbortController()
      availabilityAbortRef.current = controller
      const token = availabilityGuard.start()
      dispatch({ type: 'availabilityLoading' })
      void fetchAvailability(code, { signal: controller.signal }).then((result) => {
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
      loadAvailability(state.selectedVariableCode)
    }
  }, [state.selectedVariableCode, loadAvailability])

  // Availability follows the selected variable automatically, whether that
  // selection came from the user or from the initial auto-pick.
  useEffect(() => {
    if (state.selectedVariableCode) {
      loadAvailability(state.selectedVariableCode)
    }
  }, [state.selectedVariableCode, loadAvailability])

  const selectVariable = useCallback((code: string) => {
    dispatch({ type: 'selectVariable', code })
  }, [])

  const selectContext = useCallback((key: string) => {
    dispatch({ type: 'selectContext', key })
  }, [])

  const setAt = useCallback((value: string) => {
    dispatch({ type: 'setAt', value })
  }, [])

  const setMaxAgeSeconds = useCallback((value: string) => {
    dispatch({ type: 'setMaxAgeSeconds', value })
  }, [])

  const selectMaxAgePreset = useCallback((key: MaxAgePresetKey) => {
    dispatch({ type: 'selectMaxAgePreset', key })
  }, [])

  const setLayerVisible = useCallback((visible: boolean) => {
    dispatch({ type: 'setLayerVisible', visible })
  }, [])

  // Background layer visibility mirrors state onto the OpenLayers layer.
  useEffect(() => {
    context?.meteoLayer.setVisible(state.isLayerVisible)
  }, [context, state.isLayerVisible])

  const selectedStation = useMemo(() => {
    if (mapSelection.selected?.kind !== 'station') {
      return null
    }
    const pkid = mapSelection.selected.pkid
    return state.loadedFeatures.find((feature) => feature.station_pkid === pkid) ?? null
  }, [mapSelection.selected, state.loadedFeatures])

  const valueRange = useMemo(
    () => computeValueRange(state.loadedFeatures.map((feature) => feature.value)),
    [state.loadedFeatures],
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
    if (!context || !canLoadLayer(state) || state.selectedVariableCode === null) {
      return
    }
    const selContext = selectedContextOf(state)
    const atIso = datetimeLocalToUtcIso(state.atInput)
    if (!selContext || atIso === null) {
      return
    }
    const maxAgeSeconds = Number(state.maxAgeSecondsInput)
    const variableCode = state.selectedVariableCode
    const variable: VariableOut | undefined = state.variables.find((item) => item.code === variableCode)

    layerAbortRef.current?.abort()
    const controller = new AbortController()
    layerAbortRef.current = controller
    const token = layerGuard.start()
    dispatch({ type: 'layerLoading' })

    void fetchLayerObservations(
      { variableCode, at: atIso, maxAgeSeconds, context: selContext },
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
      const loadedProperties = collection.features.map((feature) => feature.properties)
      const values = loadedProperties.map((properties) => properties.value)
      const range = computeValueRange(values)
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
        !isStationLoaded(loadedProperties, currentSelection.selected.pkid)
      ) {
        currentSelection.select(null)
      }

      dispatch({
        type: 'layerLoaded',
        features: loadedProperties,
        appliedQuery: {
          variableCode,
          variableName: variable?.name ?? collection.meta.variable.name,
          unitCode: variable?.unit?.code ?? collection.meta.variable.unit_code,
          unitName: variable?.unit?.name ?? collection.meta.variable.unit_name,
          context: collection.meta.context,
          at: collection.meta.at,
          maxAgeSeconds: collection.meta.max_age_seconds,
        },
      })
    })
  }, [context, state, layerGuard])

  // Cancel any in-flight requests when the panel goes away.
  useEffect(() => {
    return () => {
      layerAbortRef.current?.abort()
      availabilityAbortRef.current?.abort()
    }
  }, [])

  return {
    state,
    selectedStation,
    valueRange,
    canLoadLayer: canLoadLayer(state),
    hasUnappliedChanges: hasUnappliedChanges(state),
    selectVariable,
    selectContext,
    setAt,
    setMaxAgeSeconds,
    selectMaxAgePreset,
    setLayerVisible,
    loadLayer,
    retryVariables,
    retryAvailability,
  }
}
