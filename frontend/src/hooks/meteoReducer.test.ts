import { describe, expect, it } from 'vitest'

import type { AvailabilityOut, LayerFeature, LayerFeatureProperties, VariableOut } from '../types/meteo'
import {
  canLoadLayer,
  hasDisplayedLayer,
  hasUnappliedChanges,
  DEFAULT_RADIUS_KM,
  initialMeteoState,
  isScopeUsable,
  isStationLoaded,
  layerScopeFromResponse,
  meteoReducer,
  parseRadiusKm,
  pickInitialVariableCode,
  resolveScope,
  scopesMatch,
  toGeoScope,
  type AppliedLayerQuery,
  type EffectiveScope,
  type MeteoState,
} from './meteoReducer'

const NETWORK_SCOPE: EffectiveScope = { kind: 'network' }

const VARIABLES: VariableOut[] = [
  { code: 'REL_HUMIDITY', display_name: 'Relative humidity', unit: '%', description: null, is_circular: false },
  { code: 'AIR_TEMP', display_name: 'Air temperature', unit: '°C', description: null, is_circular: false },
]

function availability(lastObservedAt: string | null = '2026-08-07T23:55:00Z'): AvailabilityOut {
  return {
    variable: { code: 'AIR_TEMP', display_name: 'Air temperature', unit: '°C', description: null, is_circular: false },
    filters: { station: null, network: null, source: null, spatial_mode: 'none', bbox: null, circle: null },
    count: lastObservedAt === null ? 0 : 10,
    first_observed_at: lastObservedAt === null ? null : '2026-08-01T00:00:00Z',
    last_observed_at: lastObservedAt,
  }
}

function feature(stationPkid: number, overrides: Partial<LayerFeatureProperties> = {}): LayerFeature {
  return {
    type: 'Feature',
    geometry: { type: 'Point', coordinates: [11, 43] },
    properties: {
      station_pkid: stationPkid,
      station_code: `S${stationPkid}`,
      station_display_name: `Station ${stationPkid}`,
      station_elevation: null,
      source: { pkid: 1, code: 'MH', display_name: 'MeteoHub' },
      network: { pkid: 1, code: 'SIR', display_name: 'SIR Toscana' },
      observation_pkid: stationPkid * 100,
      variable_code: 'AIR_TEMP',
      variable_display_name: 'Air temperature',
      value: 32.2,
      unit: '°C',
      context: {
        code: 'INSTANT_2M', processing: 'instant', period_seconds: null, level_type: 'height_above_ground', level_height: 2,
        description: 'Instantaneous value at 2 m above ground',
      },
      observed_at: '2026-08-07T23:55:00Z',
      registered_at: null,
      age_seconds: 0,
      ...overrides,
    },
  }
}

const APPLIED: AppliedLayerQuery = {
  variableCode: 'AIR_TEMP',
  variableDisplayName: 'Air temperature',
  unit: '°C',
  isCircular: false,
  at: '2026-08-07T23:55:00Z',
  maxAgeSeconds: 3600,
  scope: { kind: 'network' },
}

/** Variable selected, availability loaded, tolerance set: ready to load. */
function readyState(): MeteoState {
  let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'AIR_TEMP' })
  state = meteoReducer(state, { type: 'availabilityLoaded', availability: availability() })
  return meteoReducer(state, { type: 'setMaxAgeSeconds', value: '3600' })
}

describe('pickInitialVariableCode', () => {
  it('prefers air temperature when present', () => {
    expect(pickInitialVariableCode(VARIABLES)).toBe('AIR_TEMP')
  })

  it('falls back to the first available variable otherwise', () => {
    expect(pickInitialVariableCode([VARIABLES[0]!])).toBe('REL_HUMIDITY')
  })

  it('is null for an empty list', () => {
    expect(pickInitialVariableCode([])).toBeNull()
  })
})

describe('meteoReducer: variable selection and suggested instant', () => {
  it('auto-selects the preferred variable once variables load', () => {
    const state = meteoReducer(initialMeteoState, { type: 'variablesLoaded', variables: VARIABLES })
    expect(state.selectedVariableCode).toBe('AIR_TEMP')
  })

  it('initializes the reference instant from the latest observation, but does not mark it manual', () => {
    const state = meteoReducer(initialMeteoState, { type: 'availabilityLoaded', availability: availability() })
    expect(state.atInput).toBe('2026-08-07T23:55')
    expect(state.atManuallySet).toBe(false)
  })

  it('leaves the instant empty when the variable has no data at all', () => {
    const state = meteoReducer(initialMeteoState, { type: 'availabilityLoaded', availability: availability(null) })
    expect(state.atInput).toBe('')
  })

  it('never overwrites a manually chosen instant with a new availability load', () => {
    const manual = meteoReducer(initialMeteoState, { type: 'setAt', value: '2026-08-02T10:00' })
    expect(manual.atManuallySet).toBe(true)
    const afterReload = meteoReducer(manual, { type: 'availabilityLoaded', availability: availability() })
    expect(afterReload.atInput).toBe('2026-08-02T10:00')
  })

  it('resets availability and the suggested instant when the variable changes', () => {
    const afterSwitch = meteoReducer(readyState(), { type: 'selectVariable', code: 'REL_HUMIDITY' })
    expect(afterSwitch.selectedVariableCode).toBe('REL_HUMIDITY')
    expect(afterSwitch.availability).toBeNull()
    expect(afterSwitch.atInput).toBe('')
    expect(afterSwitch.atManuallySet).toBe(false)
  })

  it('stops reporting a layer load in flight once the variable changes (its response is discarded)', () => {
    let state = meteoReducer(readyState(), { type: 'layerLoaded', features: [feature(1)], appliedQuery: APPLIED })
    state = meteoReducer(state, { type: 'layerLoading' })
    state = meteoReducer(state, { type: 'selectVariable', code: 'REL_HUMIDITY' })
    expect(state.layerStatus).toBe('loaded')
    expect(state.appliedQuery).toEqual(APPLIED)

    let first = meteoReducer(readyState(), { type: 'layerLoading' })
    first = meteoReducer(first, { type: 'selectVariable', code: 'REL_HUMIDITY' })
    expect(first.layerStatus).toBe('idle')
  })
})

describe('isStationLoaded', () => {
  it('is true when the pkid is among the loaded features', () => {
    expect(isStationLoaded([feature(42), feature(43)], 42)).toBe(true)
  })

  it('is false when it is not (e.g. dropped by a reload)', () => {
    expect(isStationLoaded([feature(43), feature(44)], 42)).toBe(false)
  })

  it('is false for an empty feature list', () => {
    expect(isStationLoaded([], 42)).toBe(false)
  })
})

describe('meteoReducer: layer load', () => {
  it('marks the layer stale on a failed reload but keeps the previous features', () => {
    const loaded = meteoReducer(initialMeteoState, { type: 'layerLoaded', features: [feature(1)], appliedQuery: APPLIED })
    const failed = meteoReducer(loaded, { type: 'layerFailed', message: 'boom' })
    expect(failed.isStale).toBe(true)
    expect(failed.layerStatus).toBe('error')
    expect(failed.loadedFeatures).toEqual([feature(1)])
    expect(failed.appliedQuery).toEqual(APPLIED)
  })

  it('is not stale when the very first load fails (nothing to fall back to)', () => {
    const failed = meteoReducer(initialMeteoState, { type: 'layerFailed', message: 'boom' })
    expect(failed.isStale).toBe(false)
    expect(failed.appliedQuery).toBeNull()
  })
})

describe('selectors', () => {
  it('canLoadLayer requires a variable and a valid instant/tolerance', () => {
    expect(canLoadLayer(initialMeteoState, NETWORK_SCOPE)).toBe(false)

    let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'AIR_TEMP' })
    state = meteoReducer(state, { type: 'availabilityLoaded', availability: availability() })
    expect(state.maxAgeInputMode).toBe('15m') // default tolerance
    expect(state.maxAgeSecondsInput).toBe('900')
    expect(canLoadLayer(state, NETWORK_SCOPE)).toBe(true)

    const empty = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '' })
    expect(canLoadLayer(empty, NETWORK_SCOPE)).toBe(false)

    const negative = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '-1' })
    expect(canLoadLayer(negative, NETWORK_SCOPE)).toBe(false)

    const badInstant = meteoReducer(state, { type: 'setAt', value: 'not-a-date' })
    expect(canLoadLayer(badInstant, NETWORK_SCOPE)).toBe(false)
  })

  it('canLoadLayer is blocked while the radius is invalid', () => {
    const state = readyState()
    expect(canLoadLayer(state, { kind: 'radius', radiusKm: 30 })).toBe(true)
    expect(canLoadLayer(state, { kind: 'radius-invalid', message: 'x' })).toBe(false)
  })

  it('canLoadLayer is blocked while the scope is "aoi" but no AOI is currently drawn', () => {
    const state = readyState()
    expect(canLoadLayer(state, NETWORK_SCOPE)).toBe(true)
    expect(canLoadLayer(state, { kind: 'aoi-missing' })).toBe(false)
    expect(canLoadLayer(state, { kind: 'aoi', bbox: [11, 43, 12, 44] })).toBe(true)
  })
})

describe('resolveScope', () => {
  it('is "network" regardless of any AOI when mode is "network"', () => {
    expect(resolveScope('network', null, '30')).toEqual({ kind: 'network' })
    expect(resolveScope('network', [11, 43, 12, 44], '30')).toEqual({ kind: 'network' })
  })

  it('is "aoi" with the bounding box when mode is "aoi" and an AOI exists', () => {
    expect(resolveScope('aoi', [11, 43, 12, 44], '30')).toEqual({ kind: 'aoi', bbox: [11, 43, 12, 44] })
  })

  it('is "aoi-missing" when mode is "aoi" but there is no AOI', () => {
    expect(resolveScope('aoi', null, '30')).toEqual({ kind: 'aoi-missing' })
  })

  it('is "radius" with the parsed radius, whether or not an AOI exists', () => {
    expect(resolveScope('radius', null, '12.5')).toEqual({ kind: 'radius', radiusKm: 12.5 })
    expect(resolveScope('radius', [11, 43, 12, 44], ' 30 ')).toEqual({ kind: 'radius', radiusKm: 30 })
  })

  it('is "radius-invalid" with a message when the radius is unusable', () => {
    expect(resolveScope('radius', null, '0')).toEqual({ kind: 'radius-invalid', message: 'The radius must be greater than 0 km.' })
  })
})

describe('parseRadiusKm', () => {
  it('accepts positive numbers, decimals included, up to the backend limit', () => {
    expect(parseRadiusKm('30')).toEqual({ ok: true, radiusKm: 30 })
    expect(parseRadiusKm('0.25')).toEqual({ ok: true, radiusKm: 0.25 })
    expect(parseRadiusKm('1000')).toEqual({ ok: true, radiusKm: 1000 })
  })

  it.each(['', '   ', '0', '-5', 'NaN', 'Infinity', '-Infinity', 'abc', '1000.01'])('rejects %j', (input) => {
    expect(parseRadiusKm(input).ok).toBe(false)
  })

  it('defaults the input to 30 km', () => {
    expect(initialMeteoState.radiusKmInput).toBe('30')
    expect(DEFAULT_RADIUS_KM).toBe(30)
  })
})

describe('scope parameters', () => {
  it('sends at most one geographic filter, never a leftover one', () => {
    expect(toGeoScope({ kind: 'network' })).toBeUndefined()
    expect(toGeoScope({ kind: 'aoi', bbox: [11, 43, 12, 44] })).toEqual({ kind: 'bbox', bbox: [11, 43, 12, 44] })
    expect(toGeoScope({ kind: 'radius', radiusKm: 10 })).toEqual({ kind: 'radius', radiusKm: 10 })
  })

  it('treats a missing AOI and an invalid radius as unusable', () => {
    expect(isScopeUsable({ kind: 'aoi-missing' })).toBe(false)
    expect(isScopeUsable({ kind: 'radius-invalid', message: 'x' })).toBe(false)
    expect(isScopeUsable({ kind: 'radius', radiusKm: 1 })).toBe(true)
  })

  it('describes the applied scope from the backend echo', () => {
    const none = { network: null, source: null, spatial_mode: 'none' as const, bbox: null, circle: null }
    expect(layerScopeFromResponse(none)).toEqual({ kind: 'network' })
    expect(layerScopeFromResponse({ ...none, spatial_mode: 'bbox', bbox: [11, 43, 12, 44] })).toEqual({
      kind: 'aoi', bbox: [11, 43, 12, 44],
    })
    expect(layerScopeFromResponse({
      ...none, spatial_mode: 'circle',
      circle: { center: [11.88068, 43.46276], radius_km: 30, crs: 'EPSG:4326' },
    })).toEqual({ kind: 'radius', radiusKm: 30, center: [11.88068, 43.46276] })
  })
})

describe('scopesMatch', () => {
  it('matches two "network" scopes', () => {
    expect(scopesMatch({ kind: 'network' }, { kind: 'network' })).toBe(true)
  })

  it('matches two "aoi" scopes with the same bounding box', () => {
    expect(scopesMatch({ kind: 'aoi', bbox: [11, 43, 12, 44] }, { kind: 'aoi', bbox: [11, 43, 12, 44] })).toBe(true)
  })

  it('does not match "aoi" scopes with different bounding boxes (a redrawn AOI)', () => {
    expect(scopesMatch({ kind: 'aoi', bbox: [11, 43, 12, 44] }, { kind: 'aoi', bbox: [11, 43, 12, 45] })).toBe(false)
  })

  it('does not match "network" against "aoi", in either direction', () => {
    expect(scopesMatch({ kind: 'network' }, { kind: 'aoi', bbox: [11, 43, 12, 44] })).toBe(false)
    expect(scopesMatch({ kind: 'aoi', bbox: [11, 43, 12, 44] }, { kind: 'network' })).toBe(false)
  })

  it('never matches "aoi-missing" (the AOI that was applied is gone)', () => {
    expect(scopesMatch({ kind: 'aoi', bbox: [11, 43, 12, 44] }, { kind: 'aoi-missing' })).toBe(false)
  })

  it('matches "radius" scopes only with the same radius', () => {
    const applied = { kind: 'radius' as const, radiusKm: 30, center: [11.88068, 43.46276] as [number, number] }
    expect(scopesMatch(applied, { kind: 'radius', radiusKm: 30 })).toBe(true)
    expect(scopesMatch(applied, { kind: 'radius', radiusKm: 10 })).toBe(false)
    expect(scopesMatch(applied, { kind: 'radius-invalid', message: 'x' })).toBe(false)
    expect(scopesMatch(applied, { kind: 'network' })).toBe(false)
    expect(scopesMatch({ kind: 'network' }, { kind: 'radius', radiusKm: 30 })).toBe(false)
  })
})

describe('hasDisplayedLayer: legend/summary visibility survives a failed refresh', () => {
  it('is false before anything has ever loaded successfully', () => {
    expect(hasDisplayedLayer(initialMeteoState)).toBe(false)
  })

  it(
    'keeps describing temperature - not the newly selected humidity - after switching ' +
      'the selector and failing a refresh: the legend must never silently ' +
      'relabel itself with an unrelated variable/unit/range',
    () => {
      let state = meteoReducer(initialMeteoState, {
        type: 'layerLoaded',
        features: [feature(1, { value: 30 }), feature(2, { value: 32.2 })],
        appliedQuery: APPLIED,
      })
      expect(hasDisplayedLayer(state)).toBe(true)

      state = meteoReducer(state, { type: 'selectVariable', code: 'REL_HUMIDITY' })
      expect(state.selectedVariableCode).toBe('REL_HUMIDITY')
      expect(state.appliedQuery).toEqual(APPLIED)
      expect(state.loadedFeatures).toHaveLength(2)

      state = meteoReducer(state, { type: 'layerLoading' })
      state = meteoReducer(state, { type: 'layerFailed', message: 'Backend unavailable: network error' })

      expect(hasDisplayedLayer(state)).toBe(true)
      expect(state.appliedQuery).toEqual(APPLIED)
      expect(state.appliedQuery?.unit).toBe('°C')
      expect(state.loadedFeatures.map((f) => f.properties.value)).toEqual([30, 32.2])
      expect(state.layerStatus).toBe('error')
      expect(state.layerError).toBe('Backend unavailable: network error')
      expect(state.isStale).toBe(true)
    },
  )

  it('is unaffected by which variable is merely selected, only by what was ever applied', () => {
    expect(hasDisplayedLayer(readyState())).toBe(false)
  })
})

describe('hasUnappliedChanges', () => {
  function loadedState(appliedQuery: AppliedLayerQuery = APPLIED) {
    const state = meteoReducer(readyState(), { type: 'setAt', value: '2026-08-07T23:55' })
    return meteoReducer(state, { type: 'layerLoaded', features: [feature(1)], appliedQuery })
  }

  it('is false before anything has ever been applied, even with a complete selection', () => {
    expect(hasUnappliedChanges(readyState(), NETWORK_SCOPE)).toBe(false)
  })

  it('is false right after a successful load that matches the current selection', () => {
    expect(hasUnappliedChanges(loadedState(), NETWORK_SCOPE)).toBe(false)
  })

  it('becomes true after switching the variable away from what is applied', () => {
    const state = meteoReducer(loadedState(), { type: 'selectVariable', code: 'REL_HUMIDITY' })
    expect(hasUnappliedChanges(state, NETWORK_SCOPE)).toBe(true)
  })

  it('becomes true after changing the reference instant', () => {
    const state = meteoReducer(loadedState(), { type: 'setAt', value: '2026-08-02T10:00' })
    expect(hasUnappliedChanges(state, NETWORK_SCOPE)).toBe(true)
  })

  it('becomes true after changing the tolerance', () => {
    const state = meteoReducer(loadedState(), { type: 'setMaxAgeSeconds', value: '60' })
    expect(hasUnappliedChanges(state, NETWORK_SCOPE)).toBe(true)
  })

  it('is removed again once a new load applies the changed selection', () => {
    const changed = meteoReducer(loadedState(), { type: 'setMaxAgeSeconds', value: '60' })
    expect(hasUnappliedChanges(changed, NETWORK_SCOPE)).toBe(true)
    const reapplied = meteoReducer(changed, {
      type: 'layerLoaded',
      features: [feature(1)],
      appliedQuery: { ...APPLIED, maxAgeSeconds: 60 },
    })
    expect(hasUnappliedChanges(reapplied, NETWORK_SCOPE)).toBe(false)
  })

  it('becomes true when the AOI is redrawn (bounding box changes) while scoped to it', () => {
    const state = loadedState({ ...APPLIED, scope: { kind: 'aoi', bbox: [11, 43, 12, 44] } })
    expect(hasUnappliedChanges(state, { kind: 'aoi', bbox: [11, 43, 12, 44] })).toBe(false)
    expect(hasUnappliedChanges(state, { kind: 'aoi', bbox: [11, 43, 12, 45] })).toBe(true)
  })

  it('becomes true when the AOI is deleted while scoped to it', () => {
    const state = loadedState({ ...APPLIED, scope: { kind: 'aoi', bbox: [11, 43, 12, 44] } })
    expect(hasUnappliedChanges(state, { kind: 'aoi-missing' })).toBe(true)
  })

  it('becomes true when switching scope mode away from what is applied (network vs. AOI)', () => {
    expect(hasUnappliedChanges(loadedState(), { kind: 'aoi', bbox: [11, 43, 12, 44] })).toBe(true)
  })
})
