import { describe, expect, it } from 'vitest'

import { contextKey } from '../api/context'
import type { AvailabilityOut, LayerFeatureProperties, VariableOut } from '../types/meteo'
import {
  canLoadLayer,
  hasDisplayedLayer,
  hasUnappliedChanges,
  initialMeteoState,
  isStationLoaded,
  meteoReducer,
  pickInitialVariableCode,
  resolveScope,
  scopesMatch,
  selectedContextOf,
  type AppliedLayerQuery,
  type EffectiveScope,
} from './meteoReducer'

const NETWORK_SCOPE: EffectiveScope = { kind: 'network' }

const VARIABLES: VariableOut[] = [
  { pkid: 1, code: 'B10004', wmo_fxy: '010004', name: 'Pressure', unit: { pkid: 1, code: 'Pa', name: 'pascal', wmo_uri: null } },
  { pkid: 2, code: 'B12101', wmo_fxy: '012101', name: 'Temperature/air temperature', unit: { pkid: 2, code: 'K', name: 'kelvin', wmo_uri: null } },
]

const CTX1 = { level_type: 103, level_value: 2000, level_type2: null, level_value2: null, timerange: [254, 0, 0] as [number, number, number] }
const CTX2 = { level_type: 103, level_value: 10000, level_type2: null, level_value2: null, timerange: [254, 0, 0] as [number, number, number] }

function availabilityWith(...contexts: (typeof CTX1)[]): AvailabilityOut {
  return {
    variable: { pkid: 2, code: 'B12101', name: 'Temperature/air temperature', unit_code: 'K', unit_name: 'kelvin' },
    filters: { station: null, network: null, bbox: null },
    contexts: contexts.map((context) => ({
      context,
      count: 10,
      first_observed_at: '2026-08-01T00:00:00Z',
      last_observed_at: '2026-08-07T23:55:00Z',
    })),
  }
}

function feature(stationPkid: number, overrides: Partial<LayerFeatureProperties> = {}): LayerFeatureProperties {
  return {
    station_pkid: stationPkid,
    station_display_name: `Station ${stationPkid}`,
    source: 'meteohub',
    network: 'sir-toscana',
    observation_pkid: stationPkid * 100,
    variable_code: 'B12101',
    variable_name: 'Temperature/air temperature',
    value: 300,
    unit_code: 'K',
    unit_name: 'kelvin',
    observed_at: '2026-08-07T23:55:00Z',
    age_seconds: 0,
    reliable: null,
    context: CTX1,
    ...overrides,
  }
}

describe('pickInitialVariableCode', () => {
  it('prefers B12101 when present', () => {
    expect(pickInitialVariableCode(VARIABLES)).toBe('B12101')
  })

  it('falls back to the first available variable otherwise', () => {
    expect(pickInitialVariableCode([VARIABLES[0]!])).toBe('B10004')
  })

  it('is null for an empty list', () => {
    expect(pickInitialVariableCode([])).toBeNull()
  })
})

describe('meteoReducer: variable and context selection', () => {
  it('auto-selects the preferred variable once variables load', () => {
    const state = meteoReducer(initialMeteoState, { type: 'variablesLoaded', variables: VARIABLES })
    expect(state.selectedVariableCode).toBe('B12101')
  })

  it('auto-selects a single available context', () => {
    const state = meteoReducer(initialMeteoState, {
      type: 'availabilityLoaded',
      availability: availabilityWith(CTX1),
    })
    expect(state.selectedContextKey).toBe(contextKey(CTX1))
  })

  it('requires an explicit choice when several contexts are available', () => {
    const state = meteoReducer(initialMeteoState, {
      type: 'availabilityLoaded',
      availability: availabilityWith(CTX1, CTX2),
    })
    expect(state.selectedContextKey).toBeNull()
  })

  it('initializes the reference instant from the auto-selected context, but does not mark it manual', () => {
    const state = meteoReducer(initialMeteoState, {
      type: 'availabilityLoaded',
      availability: availabilityWith(CTX1),
    })
    expect(state.atInput).toBe('2026-08-07T23:55')
    expect(state.atManuallySet).toBe(false)
  })

  it('never overwrites a manually chosen instant with a new availability load', () => {
    const manual = meteoReducer(initialMeteoState, { type: 'setAt', value: '2026-08-02T10:00' })
    expect(manual.atManuallySet).toBe(true)
    const afterReload = meteoReducer(manual, {
      type: 'availabilityLoaded',
      availability: availabilityWith(CTX1),
    })
    expect(afterReload.atInput).toBe('2026-08-02T10:00')
  })

  it('does not overwrite a manual instant when the user later picks a context', () => {
    const manual = meteoReducer(initialMeteoState, { type: 'setAt', value: '2026-08-02T10:00' })
    const withAvailability = meteoReducer(manual, {
      type: 'availabilityLoaded',
      availability: availabilityWith(CTX1, CTX2),
    })
    const afterPick = meteoReducer(withAvailability, { type: 'selectContext', key: contextKey(CTX2) })
    expect(afterPick.atInput).toBe('2026-08-02T10:00')
    expect(afterPick.selectedContextKey).toBe(contextKey(CTX2))
  })

  it('resets context/instant selection when the variable changes', () => {
    const withContext = meteoReducer(initialMeteoState, {
      type: 'availabilityLoaded',
      availability: availabilityWith(CTX1),
    })
    const afterSwitch = meteoReducer(withContext, { type: 'selectVariable', code: 'B10004' })
    expect(afterSwitch.selectedContextKey).toBeNull()
    expect(afterSwitch.atInput).toBe('')
    expect(afterSwitch.atManuallySet).toBe(false)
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
  const appliedQuery: AppliedLayerQuery = {
    variableCode: 'B12101',
    variableName: 'Temperature/air temperature',
    unitCode: 'K',
    unitName: 'kelvin',
    context: CTX1,
    at: '2026-08-07T23:55:00Z',
    maxAgeSeconds: 3600,
    scope: { kind: 'network' },
  }

  it('marks the layer stale on a failed reload but keeps the previous features', () => {
    const loaded = meteoReducer(initialMeteoState, {
      type: 'layerLoaded',
      features: [feature(1)],
      appliedQuery,
    })
    const failed = meteoReducer(loaded, { type: 'layerFailed', message: 'boom' })
    expect(failed.isStale).toBe(true)
    expect(failed.layerStatus).toBe('error')
    expect(failed.loadedFeatures).toEqual([feature(1)])
    expect(failed.appliedQuery).toEqual(appliedQuery)
  })

  it('is not stale when the very first load fails (nothing to fall back to)', () => {
    const failed = meteoReducer(initialMeteoState, { type: 'layerFailed', message: 'boom' })
    expect(failed.isStale).toBe(false)
    expect(failed.appliedQuery).toBeNull()
  })
})

describe('selectors', () => {
  it('selectedContextOf resolves the chosen context object', () => {
    const state = meteoReducer(initialMeteoState, {
      type: 'availabilityLoaded',
      availability: availabilityWith(CTX1),
    })
    expect(selectedContextOf(state)).toEqual(CTX1)
  })

  it('canLoadLayer requires a variable, a context and a valid instant/tolerance', () => {
    expect(canLoadLayer(initialMeteoState, NETWORK_SCOPE)).toBe(false)

    let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'B12101' })
    state = meteoReducer(state, { type: 'availabilityLoaded', availability: availabilityWith(CTX1) })
    expect(canLoadLayer(state, NETWORK_SCOPE)).toBe(false) // no max_age_seconds yet

    state = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '3600' })
    expect(canLoadLayer(state, NETWORK_SCOPE)).toBe(true)

    const negative = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '-1' })
    expect(canLoadLayer(negative, NETWORK_SCOPE)).toBe(false)

    const badInstant = meteoReducer(state, { type: 'setAt', value: 'not-a-date' })
    expect(canLoadLayer(badInstant, NETWORK_SCOPE)).toBe(false)
  })

  it('canLoadLayer is blocked while the scope is "aoi" but no AOI is currently drawn', () => {
    let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'B12101' })
    state = meteoReducer(state, { type: 'availabilityLoaded', availability: availabilityWith(CTX1) })
    state = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '3600' })
    expect(canLoadLayer(state, NETWORK_SCOPE)).toBe(true)
    expect(canLoadLayer(state, { kind: 'aoi-missing' })).toBe(false)
    expect(canLoadLayer(state, { kind: 'aoi', bbox: [11, 43, 12, 44] })).toBe(true)
  })
})

describe('resolveScope', () => {
  it('is "network" regardless of any AOI when mode is "network"', () => {
    expect(resolveScope('network', null)).toEqual({ kind: 'network' })
    expect(resolveScope('network', [11, 43, 12, 44])).toEqual({ kind: 'network' })
  })

  it('is "aoi" with the bounding box when mode is "aoi" and an AOI exists', () => {
    expect(resolveScope('aoi', [11, 43, 12, 44])).toEqual({ kind: 'aoi', bbox: [11, 43, 12, 44] })
  })

  it('is "aoi-missing" when mode is "aoi" but there is no AOI', () => {
    expect(resolveScope('aoi', null)).toEqual({ kind: 'aoi-missing' })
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
})

describe('hasDisplayedLayer: legend/summary visibility survives a failed refresh', () => {
  const appliedQueryForA: AppliedLayerQuery = {
    variableCode: 'B12101',
    variableName: 'Temperature/air temperature',
    unitCode: 'K',
    unitName: 'kelvin',
    context: CTX1,
    at: '2026-08-07T23:55:00Z',
    maxAgeSeconds: 3600,
    scope: { kind: 'network' },
  }

  it('is false before anything has ever loaded successfully', () => {
    expect(hasDisplayedLayer(initialMeteoState)).toBe(false)
  })

  it(
    'keeps describing variable A - not the newly selected B - after switching ' +
      'the selector and failing a refresh: the legend must never silently ' +
      'relabel itself with an unrelated variable/unit/range',
    () => {
      // 1. Variable A loads successfully: this is what ends up on the map.
      let state = meteoReducer(initialMeteoState, {
        type: 'layerLoaded',
        features: [feature(1, { variable_code: 'B12101', value: 300 }), feature(2, { variable_code: 'B12101', value: 310 })],
        appliedQuery: appliedQueryForA,
      })
      expect(hasDisplayedLayer(state)).toBe(true)
      expect(state.appliedQuery?.variableCode).toBe('B12101')

      // 2. The user picks a different variable (B) in the selector. This is
      // only an in-preparation change; A's applied layer must not move.
      state = meteoReducer(state, { type: 'selectVariable', code: 'B10004' })
      expect(state.selectedVariableCode).toBe('B10004')
      expect(hasDisplayedLayer(state)).toBe(true)
      expect(state.appliedQuery).toEqual(appliedQueryForA)
      expect(state.loadedFeatures).toHaveLength(2)

      // 3. Refreshing (now for B) fails.
      state = meteoReducer(state, { type: 'layerLoading' })
      state = meteoReducer(state, { type: 'layerFailed', message: 'Backend unavailable: network error' })

      // The map/legend must still describe A: variable, unit and the
      // loaded values (and therefore the colour range) are untouched, the
      // failure is reported, and it is flagged as describing a stale
      // (pre-failure) selection so the UI can say so - all at once.
      expect(hasDisplayedLayer(state)).toBe(true)
      expect(state.appliedQuery).toEqual(appliedQueryForA)
      expect(state.appliedQuery?.unitCode).toBe('K')
      expect(state.loadedFeatures.map((f) => f.value)).toEqual([300, 310])
      expect(state.layerStatus).toBe('error')
      expect(state.layerError).toBe('Backend unavailable: network error')
      expect(state.isStale).toBe(true)

      // Retrying is still possible: nothing about this state disables it
      // (canLoadLayer depends only on the in-preparation selection, not on
      // layerStatus/isStale).
      expect(state.layerStatus).not.toBe('loading')
    },
  )

  it('is unaffected by which variable/context is merely selected, only by what was ever applied', () => {
    let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'B12101' })
    state = meteoReducer(state, { type: 'availabilityLoaded', availability: availabilityWith(CTX1) })
    expect(hasDisplayedLayer(state)).toBe(false) // selection ready, but nothing ever loaded yet
  })
})

describe('hasUnappliedChanges', () => {
  const appliedQuery: AppliedLayerQuery = {
    variableCode: 'B12101',
    variableName: 'Temperature/air temperature',
    unitCode: 'K',
    unitName: 'kelvin',
    context: CTX1,
    at: '2026-08-07T23:55:00Z',
    maxAgeSeconds: 3600,
    scope: { kind: 'network' },
  }

  function loadedState() {
    let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'B12101' })
    state = meteoReducer(state, { type: 'availabilityLoaded', availability: availabilityWith(CTX1) })
    state = meteoReducer(state, { type: 'setAt', value: '2026-08-07T23:55' })
    state = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '3600' })
    return meteoReducer(state, { type: 'layerLoaded', features: [feature(1)], appliedQuery })
  }

  it('is false before anything has ever been applied, even with a complete selection', () => {
    let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'B12101' })
    state = meteoReducer(state, { type: 'availabilityLoaded', availability: availabilityWith(CTX1) })
    state = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '3600' })
    expect(hasUnappliedChanges(state, NETWORK_SCOPE)).toBe(false)
  })

  it('is false right after a successful load that matches the current selection', () => {
    expect(hasUnappliedChanges(loadedState(), NETWORK_SCOPE)).toBe(false)
  })

  it('becomes true after switching the variable away from what is applied', () => {
    const state = meteoReducer(loadedState(), { type: 'selectVariable', code: 'B10004' })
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
      appliedQuery: { ...appliedQuery, maxAgeSeconds: 60 },
    })
    expect(hasUnappliedChanges(reapplied, NETWORK_SCOPE)).toBe(false)
  })

  it('becomes true when the AOI is redrawn (bounding box changes) while scoped to it', () => {
    const aoiApplied = { ...appliedQuery, scope: { kind: 'aoi' as const, bbox: [11, 43, 12, 44] as [number, number, number, number] } }
    let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'B12101' })
    state = meteoReducer(state, { type: 'availabilityLoaded', availability: availabilityWith(CTX1) })
    state = meteoReducer(state, { type: 'setAt', value: '2026-08-07T23:55' })
    state = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '3600' })
    state = meteoReducer(state, { type: 'layerLoaded', features: [feature(1)], appliedQuery: aoiApplied })

    expect(hasUnappliedChanges(state, { kind: 'aoi', bbox: [11, 43, 12, 44] })).toBe(false)
    expect(hasUnappliedChanges(state, { kind: 'aoi', bbox: [11, 43, 12, 45] })).toBe(true)
  })

  it('becomes true when the AOI is deleted while scoped to it', () => {
    const aoiApplied = { ...appliedQuery, scope: { kind: 'aoi' as const, bbox: [11, 43, 12, 44] as [number, number, number, number] } }
    let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'B12101' })
    state = meteoReducer(state, { type: 'availabilityLoaded', availability: availabilityWith(CTX1) })
    state = meteoReducer(state, { type: 'setAt', value: '2026-08-07T23:55' })
    state = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '3600' })
    state = meteoReducer(state, { type: 'layerLoaded', features: [feature(1)], appliedQuery: aoiApplied })

    expect(hasUnappliedChanges(state, { kind: 'aoi-missing' })).toBe(true)
  })

  it('becomes true when switching scope mode away from what is applied (network vs. AOI)', () => {
    expect(hasUnappliedChanges(loadedState(), { kind: 'aoi', bbox: [11, 43, 12, 44] })).toBe(true)
  })
})
