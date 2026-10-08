import { describe, expect, it } from 'vitest'

import { NOT_AVAILABLE, formatDisplayValue, formatMeasurement } from './unitDisplay'

describe('formatMeasurement: values are shown in the unit the API reported, never converted', () => {
  it('shows a Celsius temperature as-is', () => {
    expect(formatMeasurement(32.2, '°C')).toBe('32.2 °C')
  })

  it('does not treat a Celsius value as Kelvin (no 273.15 offset)', () => {
    expect(formatMeasurement(300, '°C')).toBe('300 °C')
    expect(formatMeasurement(-5.5, '°C')).toBe('-5.5 °C')
  })

  it('shows relative humidity in percent', () => {
    expect(formatMeasurement(45, '%')).toBe('45 %')
  })

  it('reports a missing value explicitly instead of zero', () => {
    expect(formatMeasurement(null, '°C')).toBe(NOT_AVAILABLE)
    expect(formatMeasurement(Number.NaN, '%')).toBe(NOT_AVAILABLE)
    expect(formatMeasurement(0, '°C')).toBe('0 °C')
  })
})

describe('formatDisplayValue', () => {
  it('trims trailing zeros and rounds to at most two decimals', () => {
    expect(formatDisplayValue(32)).toBe('32')
    expect(formatDisplayValue(32.256)).toBe('32.26')
  })

  it('never renders "-0" for a value that rounds to zero from below', () => {
    expect(formatDisplayValue(-0.001)).toBe('0')
    expect(formatDisplayValue(-0.03, 0)).toBe('0')
  })
})
