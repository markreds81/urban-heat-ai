import { describe, expect, it } from 'vitest'

import { displayUnitSymbolFor, displayValueFor, formatDisplayValue } from './unitDisplay'
import type { LayerFeatureProperties } from '../types/meteo'

describe('displayValueFor: B12101 (air temperature) Kelvin -> Celsius', () => {
  it('converts 305.15 K to 32 °C', () => {
    const displayed = displayValueFor('B12101', 305.15, 'K')
    expect(displayed).toEqual({ value: 32, unitSymbol: '°C', converted: true })
    expect(formatDisplayValue(displayed.value)).toBe('32')
  })

  it('converts 273.15 K to 0 °C, not "-0 °C"', () => {
    const displayed = displayValueFor('B12101', 273.15, 'K')
    expect(displayed.value).toBe(0)
    expect(formatDisplayValue(displayed.value)).toBe('0')
  })

  it('converts a below-freezing temperature correctly', () => {
    const displayed = displayValueFor('B12101', 263.15, 'K') // -10 degC
    expect(displayed.value).toBeCloseTo(-10, 10)
    expect(formatDisplayValue(displayed.value)).toBe('-10')
  })

  it('never renders "-0 °C" for a value just below freezing that rounds to zero', () => {
    const displayed = displayValueFor('B12101', 273.149, 'K') // -0.001 degC
    expect(formatDisplayValue(displayed.value, 2)).not.toBe('-0')
    expect(formatDisplayValue(displayed.value, 2)).toBe('0')
  })
})

describe('displayValueFor: other variables and unexpected units are left alone', () => {
  it('does not convert a pressure reading in Pa', () => {
    expect(displayValueFor('B10004', 101325, 'Pa')).toEqual({ value: 101325, unitSymbol: 'Pa', converted: false })
  })

  it('does not convert a different variable even if its unit happens to be K', () => {
    // Hypothetical: K also labels temperature differences/anomalies, which
    // must never get the B12101 offset just because the unit matches.
    expect(displayValueFor('B99998', 12, 'K')).toEqual({ value: 12, unitSymbol: 'K', converted: false })
  })

  it('does not convert B12101 when the unit is missing, and does not invent a unit', () => {
    expect(displayValueFor('B12101', 300, null)).toEqual({
      value: 300,
      unitSymbol: 'unit unavailable',
      converted: false,
    })
  })

  it('does not convert B12101 when the unit is present but not K', () => {
    expect(displayValueFor('B12101', 300, 'degree true')).toEqual({
      value: 300,
      unitSymbol: 'degree true',
      converted: false,
    })
  })
})

describe('displayUnitSymbolFor', () => {
  it('reports °C for B12101 in K, unchanged for everything else', () => {
    expect(displayUnitSymbolFor('B12101', 'K')).toBe('°C')
    expect(displayUnitSymbolFor('B10004', 'Pa')).toBe('Pa')
    expect(displayUnitSymbolFor('B99998', 'K')).toBe('K')
    expect(displayUnitSymbolFor('B12101', null)).toBe('unit unavailable')
  })
})

describe('formatDisplayValue', () => {
  it('trims trailing zeros, matching the app\'s existing display convention', () => {
    expect(formatDisplayValue(101325)).toBe('101,325')
    expect(formatDisplayValue(32)).toBe('32')
  })

  it('rounds to the requested maximum number of fraction digits', () => {
    expect(formatDisplayValue(1.005, 2)).toBe('1')
    expect(formatDisplayValue(-5.649, 1)).toBe('-5.6')
  })
})

describe('detail/legend consistency: both read the same conversion for the same observation', () => {
  it('shows the identical value/unit for a station detail and for the legend bound it happens to match', () => {
    const variableCode = 'B12101'
    const unitCode = 'K'
    const stationValue = 305.15 // this station's raw API value.
    const legendMax = 305.15 // the legend's range happens to be bound by this same station.

    const detailDisplay = displayValueFor(variableCode, stationValue, unitCode)
    const legendMaxDisplay = displayValueFor(variableCode, legendMax, unitCode)

    expect(detailDisplay).toEqual(legendMaxDisplay)
    expect(detailDisplay).toEqual({ value: 32, unitSymbol: '°C', converted: true })
    expect(formatDisplayValue(detailDisplay.value)).toBe(formatDisplayValue(legendMaxDisplay.value))
  })

  it('keeps the unit symbol consistent between the variable picker and the legend/detail', () => {
    expect(displayUnitSymbolFor('B12101', 'K')).toBe(displayValueFor('B12101', 300, 'K').unitSymbol)
  })
})

describe('display conversion never mutates the original data', () => {
  it('leaves the source feature\'s value/unit untouched (API/state/feature properties stay in Kelvin)', () => {
    const feature: LayerFeatureProperties = {
      station_pkid: 1,
      station_display_name: 'Firenze',
      source: 'meteohub',
      network: 'sir-toscana',
      observation_pkid: 1,
      variable_code: 'B12101',
      variable_name: 'Temperature/air temperature',
      value: 305.15,
      unit_code: 'K',
      unit_name: 'kelvin',
      observed_at: '2026-08-07T23:55:00Z',
      age_seconds: 0,
      reliable: null,
      context: { level_type: 103, level_value: 2000, level_type2: null, level_value2: null, timerange: [254, 0, 0] },
    }
    const frozen = Object.freeze({ ...feature })

    const displayed = displayValueFor(feature.variable_code, feature.value, feature.unit_code)

    expect(displayed).toEqual({ value: 32, unitSymbol: '°C', converted: true })
    expect(feature).toEqual(frozen)
    expect(feature.value).toBe(305.15)
    expect(feature.unit_code).toBe('K')
  })
})
