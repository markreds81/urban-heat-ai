import { useCallback, useEffect, useMemo, useReducer, useRef } from 'react'

import type { SelectEvent } from 'ol/interaction/Select'

import type { ApiError } from '../api/meteoClient'
import { fetchAvailability, fetchLayerObservations, fetchVariables } from '../api/meteoClient'
import type { MapContext } from '../map/createMap'
import { applyMeteoFeatures, setMeteoSelectionStyle, syncMeteoSelection } from '../map/meteoLayer'
import type { LayerFeatureProperties, VariableOut } from '../types/meteo'
import { colorForValue, computeValueRange, type ValueRange } from '../utils/valueScale'
import { createLatestRequestGuard } from '../utils/latestRequest'
import { datetimeLocalToUtcIso } from '../utils/utcTime'
import type { MeteoState } from './meteoReducer'
import { canLoadLayer, initialMeteoState, meteoReducer, selectedContextOf, selectedStationOf } from './meteoReducer'

export interface MeteoLayerController {
  state: MeteoState
  selectedStation: LayerFeatureProperties | null
  valueRange: ValueRange | null
  canLoadLayer: boolean
  selectVariable: (code: string) => void
  selectContext: (key: string) => void
  setAt: (value: string) => void
  setMaxAgeSeconds: (value: string) => void
  setLayerVisible: (visible: boolean) => void
  loadLayer: () => void
  retryVariables: () => void
  retryAvailability: () => void
  selectStation: (pkid: number | null) => void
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
 */
export function useMeteoLayer(context: MapContext | null): MeteoLayerController {
  const [state, dispatch] = useReducer(meteoReducer, initialMeteoState)

  const layerGuard = useRef(createLatestRequestGuard()).current
  const availabilityGuard = useRef(createLatestRequestGuard()).current
  const layerAbortRef = useRef<AbortController | null>(null)
  const availabilityAbortRef = useRef<AbortController | null>(null)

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

  const setLayerVisible = useCallback((visible: boolean) => {
    dispatch({ type: 'setLayerVisible', visible })
  }, [])

  const selectStation = useCallback((pkid: number | null) => {
    dispatch({ type: 'selectStation', pkid })
  }, [])

  // Background layer visibility mirrors state onto the OpenLayers layer.
  useEffect(() => {
    context?.meteoLayer.setVisible(state.isLayerVisible)
  }, [context, state.isLayerVisible])

  // Station clicks on the map become the selected-station state.
  useEffect(() => {
    if (!context) {
      return
    }
    const { meteoSelect } = context
    const handleSelect = (event: SelectEvent) => {
      const feature = event.selected[0]
      if (!feature) {
        dispatch({ type: 'selectStation', pkid: null })
        return
      }
      const properties = feature.getProperties() as LayerFeatureProperties
      dispatch({ type: 'selectStation', pkid: properties.station_pkid })
    }
    meteoSelect.on('select', handleSelect)
    return () => {
      meteoSelect.un('select', handleSelect)
    }
  }, [context])

  const valueRange = useMemo(
    () => computeValueRange(state.loadedFeatures.map((feature) => feature.value)),
    [state.loadedFeatures],
  )

  // Keeps both the visual highlight and OpenLayers' own selected-feature
  // bookkeeping (see syncMeteoSelection) in sync with the current
  // selection, whatever changed it: a map click, the detail panel's Close
  // button, or the reducer clearing the selection because the station is
  // no longer present after a reload. Re-running this after every reload
  // (via the `valueRange` dependency, which changes whenever
  // `loadedFeatures` does) also re-points OpenLayers at the *new* feature
  // object for a station that stays selected across the reload.
  useEffect(() => {
    if (!context) {
      return
    }
    syncMeteoSelection(context.meteoSelect, context.meteoSource, state.selectedStationPkid)
    setMeteoSelectionStyle(context.meteoSource, state.selectedStationPkid, (value) =>
      colorForValue(value, valueRange),
    )
  }, [context, state.selectedStationPkid, valueRange])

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
      const values = collection.features.map((feature) => feature.properties.value)
      const range = computeValueRange(values)
      // Replaces every feature; the selection-sync effect below re-points
      // OpenLayers' selected-feature bookkeeping and the highlight once the
      // reducer resolves whether the selected station is still present.
      applyMeteoFeatures(context.meteoSource, collection, (value) => colorForValue(value, range))
      dispatch({
        type: 'layerLoaded',
        features: collection.features.map((feature) => feature.properties),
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
    selectedStation: selectedStationOf(state),
    valueRange,
    canLoadLayer: canLoadLayer(state),
    selectVariable,
    selectContext,
    setAt,
    setMaxAgeSeconds,
    setLayerVisible,
    loadLayer,
    retryVariables,
    retryAvailability,
    selectStation,
  }
}
