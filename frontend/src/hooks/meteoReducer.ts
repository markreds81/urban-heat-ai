/**
 * Pure state machine for the meteo observations panel: variable/context/time
 * selection ("in preparation"), and the layer actually loaded on the map
 * ("applied" - what the legend and station detail must describe). Kept
 * framework- and OpenLayers-free so its business rules (initial variable,
 * context auto-selection, "don't silently override a manual date", "resolve
 * the station detail after a reload") are unit-testable without rendering
 * anything (see hooks/meteoReducer.test.ts).
 */
import { MAX_AGE_SECONDS_LIMIT } from '../api/meteoClient'
import { contextKey } from '../api/context'
import type { AvailabilityOut, LayerFeatureProperties, ObservationContext, VariableOut } from '../types/meteo'
import { MAX_AGE_PRESETS, type MaxAgePresetKey } from '../utils/maxAgePresets'
import { datetimeLocalToUtcIso, utcIsoToDatetimeLocal } from '../utils/utcTime'

export type LoadStatus = 'idle' | 'loading' | 'loaded' | 'error'

export interface AppliedLayerQuery {
  variableCode: string
  variableName: string | null
  unitCode: string | null
  unitName: string | null
  context: ObservationContext
  /** UTC ISO timestamp actually sent as `at`. */
  at: string
  maxAgeSeconds: number
}

export interface MeteoState {
  isLayerVisible: boolean

  variables: VariableOut[]
  variablesStatus: LoadStatus
  variablesError: string | null

  selectedVariableCode: string | null

  availability: AvailabilityOut | null
  availabilityStatus: LoadStatus
  availabilityError: string | null

  selectedContextKey: string | null

  /** `datetime-local` input value, always interpreted as UTC. */
  atInput: string
  /** Once true, availability reloads must never overwrite `atInput`. */
  atManuallySet: boolean
  maxAgeSecondsInput: string
  /**
   * Which tolerance preset is explicitly selected, independent of whether
   * `maxAgeSecondsInput` happens to numerically match one - selecting
   * "Custom" must reveal the free-form field and keep it visible while
   * typing, even if the typed value equals a preset's seconds. Read/set
   * only via `selectMaxAgePreset`/`setMaxAgeSeconds`, never derived from
   * `maxAgeSecondsInput` alone (see MeteoLayerSection.tsx).
   */
  maxAgeInputMode: MaxAgePresetKey

  layerStatus: LoadStatus
  layerError: string | null
  /** True when the displayed layer is from a load older than the last
   * (failed) attempt - it is still shown, but it is not what was just asked
   * for. */
  isStale: boolean

  /** The exact query that produced `loadedFeatures`; `null` before the
   * first successful load. Legends/details must read this, never the
   * in-preparation selection above. */
  appliedQuery: AppliedLayerQuery | null
  loadedFeatures: LayerFeatureProperties[]
}

export const initialMeteoState: MeteoState = {
  isLayerVisible: true,
  variables: [],
  variablesStatus: 'idle',
  variablesError: null,
  selectedVariableCode: null,
  availability: null,
  availabilityStatus: 'idle',
  availabilityError: null,
  selectedContextKey: null,
  atInput: '',
  atManuallySet: false,
  maxAgeSecondsInput: '',
  maxAgeInputMode: 'custom',
  layerStatus: 'idle',
  layerError: null,
  isStale: false,
  appliedQuery: null,
  loadedFeatures: [],
}

export type MeteoAction =
  | { type: 'variablesLoading' }
  | { type: 'variablesLoaded'; variables: VariableOut[] }
  | { type: 'variablesFailed'; message: string }
  | { type: 'selectVariable'; code: string }
  | { type: 'availabilityLoading' }
  | { type: 'availabilityLoaded'; availability: AvailabilityOut }
  | { type: 'availabilityFailed'; message: string }
  | { type: 'selectContext'; key: string }
  | { type: 'setAt'; value: string }
  | { type: 'setMaxAgeSeconds'; value: string }
  | { type: 'selectMaxAgePreset'; key: MaxAgePresetKey }
  | { type: 'setLayerVisible'; visible: boolean }
  | { type: 'layerLoading' }
  | { type: 'layerLoaded'; features: LayerFeatureProperties[]; appliedQuery: AppliedLayerQuery }
  | { type: 'layerFailed'; message: string }

/** As required: prefer B12101 when present, else the first available variable. */
export function pickInitialVariableCode(variables: VariableOut[]): string | null {
  const preferred = variables.find((variable) => variable.code === 'B12101')
  if (preferred) {
    return preferred.code
  }
  return variables[0]?.code ?? null
}

export function meteoReducer(state: MeteoState, action: MeteoAction): MeteoState {
  switch (action.type) {
    case 'variablesLoading':
      return { ...state, variablesStatus: 'loading', variablesError: null }

    case 'variablesLoaded':
      return {
        ...state,
        variables: action.variables,
        variablesStatus: 'loaded',
        variablesError: null,
        selectedVariableCode: state.selectedVariableCode ?? pickInitialVariableCode(action.variables),
      }

    case 'variablesFailed':
      return { ...state, variablesStatus: 'error', variablesError: action.message }

    case 'selectVariable':
      // A deliberate variable change starts a fresh selection: the previous
      // variable's context/time choices do not apply to the new one. The
      // currently displayed layer is untouched until an explicit reload.
      return {
        ...state,
        selectedVariableCode: action.code,
        availability: null,
        availabilityStatus: 'idle',
        availabilityError: null,
        selectedContextKey: null,
        atInput: '',
        atManuallySet: false,
      }

    case 'availabilityLoading':
      return { ...state, availabilityStatus: 'loading', availabilityError: null }

    case 'availabilityLoaded': {
      const contexts = action.availability.contexts
      const onlyContext = contexts.length === 1 ? contexts[0] : undefined
      let atInput = state.atInput
      if (!state.atManuallySet && onlyContext) {
        atInput = utcIsoToDatetimeLocal(onlyContext.last_observed_at)
      }
      return {
        ...state,
        availability: action.availability,
        availabilityStatus: 'loaded',
        availabilityError: null,
        selectedContextKey: onlyContext ? contextKey(onlyContext.context) : null,
        atInput,
      }
    }

    case 'availabilityFailed':
      return { ...state, availabilityStatus: 'error', availabilityError: action.message }

    case 'selectContext': {
      let atInput = state.atInput
      if (!state.atManuallySet) {
        const match = state.availability?.contexts.find((c) => contextKey(c.context) === action.key)
        if (match) {
          atInput = utcIsoToDatetimeLocal(match.last_observed_at)
        }
      }
      return { ...state, selectedContextKey: action.key, atInput }
    }

    case 'setAt':
      return { ...state, atInput: action.value, atManuallySet: true }

    case 'setMaxAgeSeconds':
      // Only ever dispatched from the free-form field, which is only
      // rendered while maxAgeInputMode === 'custom' - so this never needs
      // to touch the mode itself, and typing a value that happens to equal
      // a preset's seconds never silently leaves Custom.
      return { ...state, maxAgeSecondsInput: action.value }

    case 'selectMaxAgePreset': {
      const preset = MAX_AGE_PRESETS.find((candidate) => candidate.key === action.key)
      if (preset && preset.seconds !== null) {
        return { ...state, maxAgeInputMode: preset.key, maxAgeSecondsInput: String(preset.seconds) }
      }
      // 'custom' (or an unrecognized key, defensively): keep the current
      // value exactly as it is and just reveal the free-form field.
      return { ...state, maxAgeInputMode: 'custom' }
    }

    case 'setLayerVisible':
      return { ...state, isLayerVisible: action.visible }

    case 'layerLoading':
      return { ...state, layerStatus: 'loading', layerError: null }

    case 'layerLoaded':
      return {
        ...state,
        layerStatus: 'loaded',
        layerError: null,
        isStale: false,
        appliedQuery: action.appliedQuery,
        loadedFeatures: action.features,
      }

    case 'layerFailed':
      return {
        ...state,
        layerStatus: 'error',
        layerError: action.message,
        isStale: state.appliedQuery !== null,
      }

    default:
      return state
  }
}

/** Whether `pkid` is one of the currently loaded features - used to close
 * (or keep open) the station detail after a reload; see useMeteoLayer.ts,
 * which owns the selected station via the shared map-selection state, not
 * this reducer. */
export function isStationLoaded(features: LayerFeatureProperties[], pkid: number): boolean {
  return features.some((feature) => feature.station_pkid === pkid)
}

/** Whether the current in-preparation selection is complete and valid
 * enough to send a layer request. Mirrors backend validation bounds
 * (`max_age_seconds`) so obviously invalid input fails locally first. */
export function canLoadLayer(state: MeteoState): boolean {
  if (state.selectedVariableCode === null || state.selectedContextKey === null) {
    return false
  }
  if (datetimeLocalToUtcIso(state.atInput) === null) {
    return false
  }
  if (state.maxAgeSecondsInput.trim() === '') {
    // Number('') is 0, which would otherwise be mistaken for a deliberate,
    // valid zero-second tolerance.
    return false
  }
  const maxAgeSeconds = Number(state.maxAgeSecondsInput)
  return Number.isFinite(maxAgeSeconds) && maxAgeSeconds >= 0 && maxAgeSeconds <= MAX_AGE_SECONDS_LIMIT
}

/**
 * Whether something is currently displayed on the map (`appliedQuery`/
 * `loadedFeatures`), independent of `layerStatus`. A failed reload
 * (`layerStatus === 'error'`) never clears `appliedQuery` - the map keeps
 * showing the last successful load - so the legend/summary describing that
 * load must stay visible through a failed reload too; it must not be gated
 * on `layerStatus`, which only reports the *last attempt*, not what is
 * actually on the map.
 */
export function hasDisplayedLayer(state: MeteoState): boolean {
  return state.appliedQuery !== null
}

export function selectedContextOf(state: MeteoState): ObservationContext | null {
  if (!state.availability || state.selectedContextKey === null) {
    return null
  }
  const match = state.availability.contexts.find((c) => contextKey(c.context) === state.selectedContextKey)
  return match ? match.context : null
}

/**
 * Whether the in-preparation selection (variable/context/instant/tolerance)
 * differs from `appliedQuery` - i.e. what is actually on the map is not
 * what the controls currently say. `false` before anything has ever been
 * applied: an untouched, ready-to-load selection is not itself a "change".
 * Becomes `false` again automatically once a load succeeds, because
 * `appliedQuery` is then updated to match; no separate bookkeeping needed.
 */
export function hasUnappliedChanges(state: MeteoState): boolean {
  const applied = state.appliedQuery
  if (!applied) {
    return false
  }
  if (state.selectedVariableCode !== applied.variableCode) {
    return true
  }
  const currentContext = selectedContextOf(state)
  if (!currentContext || contextKey(currentContext) !== contextKey(applied.context)) {
    return true
  }
  if (datetimeLocalToUtcIso(state.atInput) !== applied.at) {
    return true
  }
  if (state.maxAgeSecondsInput.trim() === '') {
    return true
  }
  const maxAgeSeconds = Number(state.maxAgeSecondsInput)
  return !Number.isFinite(maxAgeSeconds) || maxAgeSeconds !== applied.maxAgeSeconds
}
