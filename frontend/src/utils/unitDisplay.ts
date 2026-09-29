/**
 * Presentation-only unit handling for the meteo observations layer.
 *
 * The API response, the reducer state (hooks/meteoReducer.ts) and the map
 * feature properties (types/meteo.ts) always keep the original value and
 * unit exactly as the backend returned them - nothing here mutates them.
 * Components call `displayValueFor`/`displayUnitSymbolFor` only at render
 * time, to decide what to *show*.
 *
 * Kelvin-to-Celsius (`°C = K - 273.15`) is enabled for `B12101` (air
 * temperature) only, and only when the API's own unit for that observation
 * is `K`. `K` is also the unit BUFR uses for temperature *differences* and
 * anomalies, which do not convert with a simple offset - applying
 * `- 273.15` to every `K`-labelled variable would silently corrupt those.
 * Add another descriptor to `CELSIUS_CONVERTIBLE_VARIABLES` only after
 * verifying it is itself an absolute temperature, never merely because its
 * unit happens to be `K`.
 */

const KELVIN_TO_CELSIUS_OFFSET = 273.15

const CELSIUS_CONVERTIBLE_VARIABLES: ReadonlySet<string> = new Set(['B12101'])

export interface DisplayValue {
  /** The value to render (unconverted unless `converted` is true). */
  value: number
  /** Unit symbol to render next to it - never invented when `unitCode` is
   * missing or not recognized for conversion. */
  unitSymbol: string
  /** True when `value`/`unitSymbol` differ from the API's own value/unit. */
  converted: boolean
}

function isCelsiusConvertible(variableCode: string, unitCode: string | null): boolean {
  return unitCode === 'K' && CELSIUS_CONVERTIBLE_VARIABLES.has(variableCode)
}

/**
 * Display value/unit for one observation of `variableCode`, whose original
 * `value` is in `unitCode` (the API's own unit code; `null` when the API
 * could not resolve one). Anything not explicitly enabled for conversion -
 * a different variable, an unexpected or missing unit - is returned
 * unchanged, with `unitCode` reused verbatim rather than guessed at or
 * mislabelled as Celsius.
 */
export function displayValueFor(variableCode: string, value: number, unitCode: string | null): DisplayValue {
  if (isCelsiusConvertible(variableCode, unitCode)) {
    return { value: value - KELVIN_TO_CELSIUS_OFFSET, unitSymbol: '°C', converted: true }
  }
  return { value, unitSymbol: unitCode ?? 'unit unavailable', converted: false }
}

/**
 * Display unit alone, e.g. for a variable picker option where there is no
 * single observation value to convert.
 */
export function displayUnitSymbolFor(variableCode: string, unitCode: string | null): string {
  return isCelsiusConvertible(variableCode, unitCode) ? '°C' : (unitCode ?? 'unit unavailable')
}

/**
 * Rounds and formats a display value, e.g. the result of `displayValueFor`.
 * Rounds first and only then normalizes an exact zero, so a value that
 * rounds to zero from below (e.g. -0.03 at 0 fraction digits) is never
 * rendered as "-0" - `Intl.NumberFormat` does not do this on its own.
 * `fractionDigits` only sets the *maximum*, matching this app's existing
 * convention of trimming trailing zeros (e.g. a whole-number Celsius value
 * renders as "32", not "32.00").
 */
export function formatDisplayValue(value: number, fractionDigits = 2): string {
  const factor = 10 ** fractionDigits
  const rounded = Math.round(value * factor) / factor
  const normalized = rounded === 0 ? 0 : rounded
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: fractionDigits }).format(normalized)
}
