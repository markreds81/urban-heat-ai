/**
 * A simple, explicitly non-scientific value-to-colour scale for the
 * observations layer, computed from whatever data is currently loaded (see
 * README.md, "API del backend"; the API never says a data point is "hot" or "cold").
 * This is a plain linear colour gradient over the loaded values' min/max,
 * not an interpolation, heatmap, or risk/health threshold of any kind.
 */

export interface ValueRange {
  min: number
  max: number
}

/**
 * Range of the finite values in `values`; `null` when there are none (no
 * points loaded, or every value was unexpectedly non-finite).
 * Non-finite values (NaN/Infinity) are never contractually expected from
 * the API - `value` is a required, non-null `double precision` column -
 * but are filtered out defensively rather than propagated into Math.min/max,
 * which would otherwise poison the whole range with NaN.
 */
export function computeValueRange(values: number[]): ValueRange | null {
  const finite = values.filter((value) => Number.isFinite(value))
  if (finite.length === 0) {
    return null
  }
  return { min: Math.min(...finite), max: Math.max(...finite) }
}

/**
 * Normalizes `value` to `[0, 1]` within `range`. A single-point range
 * (`min === max`, including a range built from exactly one value, or from
 * many equal values) maps to the midpoint rather than dividing by zero.
 */
export function normalizeValue(value: number, range: ValueRange): number {
  if (!Number.isFinite(value) || range.max === range.min) {
    return 0.5
  }
  return (value - range.min) / (range.max - range.min)
}

const LOW_COLOR = { r: 33, g: 102, b: 172 }
const HIGH_COLOR = { r: 178, g: 24, b: 43 }

/** Linear-interpolates a low→high colour for `t` in `[0, 1]` (clamped). */
export function colorForNormalizedValue(t: number): string {
  const clamped = Math.min(1, Math.max(0, t))
  const r = Math.round(LOW_COLOR.r + (HIGH_COLOR.r - LOW_COLOR.r) * clamped)
  const g = Math.round(LOW_COLOR.g + (HIGH_COLOR.g - LOW_COLOR.g) * clamped)
  const b = Math.round(LOW_COLOR.b + (HIGH_COLOR.b - LOW_COLOR.b) * clamped)
  return `rgb(${r}, ${g}, ${b})`
}

/** Neutral colour for a value that cannot be placed on the scale. */
export const UNSCALED_COLOR = '#8a8f98'

/** Colour for `value` given the currently loaded `range` (`null` → neutral). */
export function colorForValue(value: number, range: ValueRange | null): string {
  if (range === null || !Number.isFinite(value)) {
    return UNSCALED_COLOR
  }
  return colorForNormalizedValue(normalizeValue(value, range))
}
