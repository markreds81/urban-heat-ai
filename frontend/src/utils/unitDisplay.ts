/**
 * Presentation-only formatting of operational measurement values.
 *
 * The backend already returns every value in the unit of its variable
 * (from the operational catalog, e.g. °C, %, hPa) together with that unit
 * (see README.md, "Unità, timestamp e paginazione"). Nothing here converts a
 * value: it is only rounded for display and paired with the unit the API
 * reported. A missing value is shown as such, never as zero.
 */

/** Text shown wherever a value, timestamp or attribute is absent. */
export const NOT_AVAILABLE = 'Not available'

/**
 * Rounds and formats a value for display. Rounds first and only then
 * normalizes an exact zero, so a value that rounds to zero from below
 * (e.g. -0.03 at 0 fraction digits) is never rendered as "-0" -
 * `Intl.NumberFormat` does not do this on its own. `fractionDigits` only
 * sets the *maximum*, trimming trailing zeros (e.g. "32", not "32.00").
 */
export function formatDisplayValue(value: number, fractionDigits = 2): string {
  const factor = 10 ** fractionDigits
  const rounded = Math.round(value * factor) / factor
  const normalized = rounded === 0 ? 0 : rounded
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: fractionDigits }).format(normalized)
}

/** `value` with its unit, e.g. "32.2 °C" or "45 %"; `null` (absent) is
 * reported as {@link NOT_AVAILABLE}, never as 0. */
export function formatMeasurement(value: number | null, unit: string): string {
  if (value === null || !Number.isFinite(value)) {
    return NOT_AVAILABLE
  }
  return `${formatDisplayValue(value)} ${unit}`
}
