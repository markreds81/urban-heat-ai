import { describe, expect, it } from 'vitest'

import { contextKey } from '../api/context'
import type { AvailabilityOut, LayerFeatureProperties, VariableOut } from '../types/meteo'
import {
  canLoadLayer,
  hasDisplayedLayer,
  initialMeteoState,
  meteoReducer,
  pickInitialVariableCode,
  selectedContextOf,
  selectedStationOf,
  type AppliedLayerQuery,
  type MeteoState,
} from './meteoReducer'

const VARIABLES: VariableOut[] = [
  { pkid: 1, code: 'B10004', wmo_fxy: '010004', name: 'Pressure', unit: { pkid: 1, code: 'Pa', name: 'pascal', wmo_uri: null } },
  { pkid: 2, code: 'B12101', wmo_fxy: '012101', name: 'Temperature/air temperature', unit: { pkid: 2, code: 'K', name: 'kelvin', wmo_uri: null } },
]

const CTX1 = { level_type: 103, level_value: 2000, level_type2: null, level_value2: null, timerange: [254, 0, 0] as [number, number, number] }
const CTX2 = { level_type: 103, level_value: 10000, level_type2: null, level_value2: null, timerange: [254, 0, 0] as [number, number, number] }

function availabilityWith(...contexts: (typeof CTX1)[]): AvailabilityOut {
  return {
    variable: { pkid: 2, code: 'B12101', name: 'Temperature/air temperature', unit_code: 'K', unit_name: 'kelvin' },
    filters: { station: null, network: null },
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
    station_name: `Station ${stationPkid}`,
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

describe('meteoReducer: layer load and selection', () => {
  const appliedQuery: AppliedLayerQuery = {
    variableCode: 'B12101',
    variableName: 'Temperature/air temperature',
    unitCode: 'K',
    unitName: 'kelvin',
    context: CTX1,
    at: '2026-08-07T23:55:00Z',
    maxAgeSeconds: 3600,
  }

  it('keeps the selected station when it is still present after a reload', () => {
    const selected = meteoReducer(initialMeteoState, { type: 'selectStation', pkid: 42 })
    const reloaded = meteoReducer(selected, {
      type: 'layerLoaded',
      features: [feature(42), feature(43)],
      appliedQuery,
    })
    expect(reloaded.selectedStationPkid).toBe(42)
  })

  it('closes the detail when the selected station is no longer present', () => {
    const selected = meteoReducer(initialMeteoState, { type: 'selectStation', pkid: 42 })
    const reloaded = meteoReducer(selected, {
      type: 'layerLoaded',
      features: [feature(43), feature(44)],
      appliedQuery,
    })
    expect(reloaded.selectedStationPkid).toBeNull()
  })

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

  it('selectedStationOf resolves the selected feature by station pkid', () => {
    let state: MeteoState = meteoReducer(initialMeteoState, {
      type: 'layerLoaded',
      features: [feature(1), feature(2)],
      appliedQuery: {
        variableCode: 'B12101', variableName: null, unitCode: null, unitName: null,
        context: CTX1, at: '2026-08-07T23:55:00Z', maxAgeSeconds: 3600,
      },
    })
    state = meteoReducer(state, { type: 'selectStation', pkid: 2 })
    expect(selectedStationOf(state)?.station_pkid).toBe(2)
  })

  it('canLoadLayer requires a variable, a context and a valid instant/tolerance', () => {
    expect(canLoadLayer(initialMeteoState)).toBe(false)

    let state = meteoReducer(initialMeteoState, { type: 'selectVariable', code: 'B12101' })
    state = meteoReducer(state, { type: 'availabilityLoaded', availability: availabilityWith(CTX1) })
    expect(canLoadLayer(state)).toBe(false) // no max_age_seconds yet

    state = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '3600' })
    expect(canLoadLayer(state)).toBe(true)

    const negative = meteoReducer(state, { type: 'setMaxAgeSeconds', value: '-1' })
    expect(canLoadLayer(negative)).toBe(false)

    const badInstant = meteoReducer(state, { type: 'setAt', value: 'not-a-date' })
    expect(canLoadLayer(badInstant)).toBe(false)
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
