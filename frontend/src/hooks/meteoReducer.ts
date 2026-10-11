/**
 * Pure state machine for the meteo observations panel: variable/time
 * selection ("in preparation"), and the layer actually loaded on the map
 * ("applied" - what the legend and station detail must describe). Kept
 * framework- and OpenLayers-free so its business rules (initial variable,
 * "don't silently override a manual date", "resolve the station detail
 * after a reload") are unit-testable without rendering anything (see
 * hooks/meteoReducer.test.ts).
 */
import { MAX_AGE_SECONDS_LIMIT, MAX_RADIUS_KM, type GeoScope } from '../api/meteoClient'
import type { BoundingBox4326, LonLat } from '../types/aoi'
import type { AvailabilityOut, AvailabilityScope, LayerFeature, VariableOut } from '../types/meteo'
import { MAX_AGE_PRESETS, type MaxAgePresetKey } from '../utils/maxAgePresets'
import { datetimeLocalToUtcIso, utcIsoToDatetimeLocal } from '../utils/utcTime'

export type LoadStatus = 'idle' | 'loading' | 'loaded' | 'error'

/** The user's choice of geographic scope - independent of whether an AOI
 * actually exists right now or the radius typed is valid (see `resolveScope`
 * below, which reconciles them): picking "Area of interest" or "Around
 * Arezzo" is a preserved, deliberate choice, not re-derived from whether an
 * AOI happens to be present at any given render. Switching mode never
 * discards the drawn AOI or the typed radius. */
export type ScopeMode = 'network' | 'aoi' | 'radius'

/** Initial "Around Arezzo" radius, in kilometres. */
export const DEFAULT_RADIUS_KM = 30

/** A usable scope: what a request can actually be sent for. `radius` is in
 * kilometres from the conventional centre of Arezzo (fixed by the backend). */
export type UsableScope =
  | { kind: 'network' }
  | { kind: 'aoi'; bbox: BoundingBox4326 }
  | { kind: 'radius'; radiusKm: number }

/** The scope actually usable right now, or why not. `'aoi-missing'` is
 * `mode === 'aoi'` with no AOI currently drawn, `'radius-invalid'` is
 * `mode === 'radius'` with an unusable radius - both distinct from
 * `'network'` so callers never silently treat them as "the whole network",
 * which would misrepresent what is about to be requested. */
export type EffectiveScope =
  | UsableScope
  | { kind: 'aoi-missing' }
  | { kind: 'radius-invalid'; message: string }

/** The scope of an already-applied request, as echoed by the backend -
 * always resolvable (loading is blocked while the scope is unusable, see
 * `canLoadLayer`), so every applied query has an unambiguous scope to
 * compare future selections against. `center` is the circle centre the
 * backend reports ([lon, lat], EPSG:4326). */
export type LayerScope =
  | { kind: 'network' }
  | { kind: 'aoi'; bbox: BoundingBox4326 }
  | { kind: 'radius'; radiusKm: number; center: LonLat }

export type RadiusParseResult = { ok: true; radiusKm: number } | { ok: false; message: string }

/** Validates the "Radius (km)" input exactly as the backend does
 * (backend/app/geo.py, `validate_radius_km`): positive, finite, at most
 * `MAX_RADIUS_KM`; decimals allowed. */
export function parseRadiusKm(input: string): RadiusParseResult {
  const trimmed = input.trim()
  if (trimmed === '') {
    // Number('') is 0: never mistake an empty field for a value.
    return { ok: false, message: 'Enter a radius in kilometres.' }
  }
  const radiusKm = Number(trimmed)
  if (!Number.isFinite(radiusKm)) {
    return { ok: false, message: 'The radius must be a finite number.' }
  }
  if (radiusKm <= 0) {
    return { ok: false, message: 'The radius must be greater than 0 km.' }
  }
  if (radiusKm > MAX_RADIUS_KM) {
    return { ok: false, message: `The radius must be at most ${MAX_RADIUS_KM} km.` }
  }
  return { ok: true, radiusKm }
}

export function resolveScope(
  mode: ScopeMode,
  aoiBoundingBox: BoundingBox4326 | null,
  radiusKmInput: string,
): EffectiveScope {
  if (mode === 'network') {
    return { kind: 'network' }
  }
  if (mode === 'radius') {
    const radius = parseRadiusKm(radiusKmInput)
    return radius.ok ? { kind: 'radius', radiusKm: radius.radiusKm } : { kind: 'radius-invalid', message: radius.message }
  }
  return aoiBoundingBox ? { kind: 'aoi', bbox: aoiBoundingBox } : { kind: 'aoi-missing' }
}

export function isScopeUsable(scope: EffectiveScope): scope is UsableScope {
  return scope.kind !== 'aoi-missing' && scope.kind !== 'radius-invalid'
}

/** The request parameters of a usable scope: at most one geographic filter,
 * never a leftover bbox in radius mode or vice versa. */
export function toGeoScope(scope: UsableScope): GeoScope | undefined {
  switch (scope.kind) {
    case 'network':
      return undefined
    case 'aoi':
      return { kind: 'bbox', bbox: scope.bbox }
    case 'radius':
      return { kind: 'radius', radiusKm: scope.radiusKm }
  }
}

/** The applied scope, described from the backend's own echo - never from
 * the selector state, which may have changed while the request was in
 * flight. */
export function layerScopeFromResponse(scope: AvailabilityScope): LayerScope {
  if (scope.spatial_mode === 'bbox' && scope.bbox) {
    return { kind: 'aoi', bbox: scope.bbox }
  }
  if (scope.spatial_mode === 'circle' && scope.circle) {
    return { kind: 'radius', radiusKm: scope.circle.radius_km, center: scope.circle.center }
  }
  return { kind: 'network' }
}

function boundingBoxesEqual(a: BoundingBox4326, b: BoundingBox4326): boolean {
  return a[0] === b[0] && a[1] === b[1] && a[2] === b[2] && a[3] === b[3]
}

/** Whether `applied` (an already-resolved `LayerScope`) matches `current`
 * (possibly not yet resolvable) - used to decide whether the applied layer
 * was loaded for a scope that no longer matches the current selection. */
export function scopesMatch(applied: LayerScope, current: EffectiveScope): boolean {
  switch (current.kind) {
    case 'network':
      return applied.kind === 'network'
    case 'aoi':
      return applied.kind === 'aoi' && boundingBoxesEqual(applied.bbox, current.bbox)
    case 'radius':
      return applied.kind === 'radius' && applied.radiusKm === current.radiusKm
    default:
      // 'aoi-missing' / 'radius-invalid': nothing currently reproduces the
      // applied scope.
      return false
  }
}

export interface AppliedLayerQuery {
  variableCode: string
  variableDisplayName: string
  /** Unit symbol reported by the backend for this variable (e.g. `°C`). */
  unit: string
  /** Circular quantity (e.g. wind direction): no linear colour scale. */
  isCircular: boolean
  /** UTC ISO timestamp actually sent as `at`. */
  at: string
  maxAgeSeconds: number
  /** The geographic scope actually used for this load - compared against
   * the *current* selection by `hasUnappliedChanges`, so redrawing or
   * deleting the AOI a load used is visible as "Changes not applied"
   * instead of silently describing a scope that no longer applies. */
  scope: LayerScope
}

export interface MeteoState {
  isLayerVisible: boolean

  variables: VariableOut[]
  variablesStatus: LoadStatus
  variablesError: string | null

  selectedVariableCode: string | null

  /** Overall extent (count, first/last instant) of the selected variable
   * in the current scope - only used to suggest an initial reference
   * instant and to say when there is no data at all. */
  availability: AvailabilityOut | null
  availabilityStatus: LoadStatus
  availabilityError: string | null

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

  /** User's chosen geographic scope - see `ScopeMode`/`resolveScope`. Reset
   * to `'network'` only ever happens via explicit `setScopeMode`, never
   * because the AOI was deleted (that surfaces through `EffectiveScope`
   * turning `'aoi-missing'`, not through silently switching this back). */
  scopeMode: ScopeMode
  /** "Radius (km)" input of the "Around Arezzo" scope, kept as typed (see
   * `parseRadiusKm`) and preserved while another mode is selected. */
  radiusKmInput: string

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
  /** Features (EPSG:4326 geometry + properties) of the applied load. */
  loadedFeatures: LayerFeature[]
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
  atInput: '',
  atManuallySet: false,
  // Default tolerance: the '15 min' preset (see utils/maxAgePresets.ts).
  maxAgeSecondsInput: String(15 * 60),
  maxAgeInputMode: '15m',
  scopeMode: 'network',
  radiusKmInput: String(DEFAULT_RADIUS_KM),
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
  | { type: 'availabilityUnavailable' }
  | { type: 'availabilityLoading' }
  | { type: 'availabilityLoaded'; availability: AvailabilityOut }
  | { type: 'availabilityFailed'; message: string }
  | { type: 'setAt'; value: string }
  | { type: 'setMaxAgeSeconds'; value: string }
  | { type: 'selectMaxAgePreset'; key: MaxAgePresetKey }
  | { type: 'setScopeMode'; mode: ScopeMode }
  | { type: 'setRadiusKm'; value: string }
  | { type: 'setLayerVisible'; visible: boolean }
  | { type: 'layerLoading' }
  | { type: 'layerLoaded'; features: LayerFeature[]; appliedQuery: AppliedLayerQuery }
  | { type: 'layerFailed'; message: string }

/** Catalog code preferred as the initial selection when available. */
export const PREFERRED_VARIABLE_CODE = 'AIR_TEMP'

/** Prefer air temperature when the catalog offers it, else the first variable. */
export function pickInitialVariableCode(variables: VariableOut[]): string | null {
  const preferred = variables.find((variable) => variable.code === PREFERRED_VARIABLE_CODE)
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
      // variable's suggested instant does not apply to the new one. The
      // currently displayed layer is untouched until an explicit reload; a
      // layer load still in flight for the previous selection is cancelled
      // by the caller (see useMeteoLayer.ts), so it is no longer "loading".
      return {
        ...state,
        selectedVariableCode: action.code,
        availability: null,
        availabilityStatus: 'idle',
        availabilityError: null,
        atInput: '',
        atManuallySet: false,
        layerStatus: state.layerStatus === 'loading' ? (state.appliedQuery ? 'loaded' : 'idle') : state.layerStatus,
      }

    case 'availabilityUnavailable':
      return {
        ...state,
        availability: null,
        availabilityStatus: 'idle',
        availabilityError: null,
      }

    case 'availabilityLoading':
      return { ...state, availabilityStatus: 'loading', availabilityError: null }

    case 'availabilityLoaded': {
      // Suggest the latest instant with data for this variable, unless the
      // user already chose one (or there is no data at all).
      const lastObservedAt = action.availability.last_observed_at
      const atInput =
        !state.atManuallySet && lastObservedAt !== null ? utcIsoToDatetimeLocal(lastObservedAt) : state.atInput
      return {
        ...state,
        availability: action.availability,
        availabilityStatus: 'loaded',
        availabilityError: null,
        atInput,
      }
    }

    case 'availabilityFailed':
      return { ...state, availabilityStatus: 'error', availabilityError: action.message }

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

    case 'setScopeMode':
      return { ...state, scopeMode: action.mode }

    case 'setRadiusKm':
      return { ...state, radiusKmInput: action.value }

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
export function isStationLoaded(features: LayerFeature[], pkid: number): boolean {
  return features.some((feature) => feature.properties.station_pkid === pkid)
}

/** Whether the current in-preparation selection is complete and valid
 * enough to send a layer request. Mirrors backend validation bounds
 * (`max_age_seconds`) so obviously invalid input fails locally first.
 * `scope` must already be resolved (`'aoi-missing'`/`'radius-invalid'`
 * block loading - there is nothing meaningful to send, and silently falling
 * back to the whole network would load something the user did not ask for). */
export function canLoadLayer(state: MeteoState, scope: EffectiveScope): boolean {
  if (!isScopeUsable(scope)) {
    return false
  }
  if (state.selectedVariableCode === null) {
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

/**
 * Whether the in-preparation selection (variable/instant/tolerance/
 * scope) differs from `appliedQuery` - i.e. what is actually on the map is
 * not what the controls currently say. `false` before anything has ever
 * been applied: an untouched, ready-to-load selection is not itself a
 * "change". Becomes `false` again automatically once a load succeeds,
 * because `appliedQuery` is then updated to match; no separate bookkeeping
 * needed. `scope` is the *current* selection (from `resolveScope`) - a
 * scope that no longer matches what was applied (a redrawn/deleted AOI
 * while the layer was loaded with the old one, or vice versa) counts as
 * unapplied, exactly like any other changed filter - including when
 * `scope.kind === 'aoi-missing'` (there is no way to currently reproduce
 * the applied AOI scope, so the map's contents are not what the current
 * selection asks for).
 */
export function hasUnappliedChanges(state: MeteoState, scope: EffectiveScope): boolean {
  const applied = state.appliedQuery
  if (!applied) {
    return false
  }
  if (state.selectedVariableCode !== applied.variableCode) {
    return true
  }
  if (datetimeLocalToUtcIso(state.atInput) !== applied.at) {
    return true
  }
  if (state.maxAgeSecondsInput.trim() === '') {
    return true
  }
  if (!scopesMatch(applied.scope, scope)) {
    return true
  }
  const maxAgeSeconds = Number(state.maxAgeSecondsInput)
  return !Number.isFinite(maxAgeSeconds) || maxAgeSeconds !== applied.maxAgeSeconds
}
