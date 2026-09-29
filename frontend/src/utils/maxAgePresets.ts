/**
 * Convenience presets for the meteo layer's max-age tolerance. Purely a UI
 * shortcut: they set the same `maxAgeSecondsInput` the free-form "Custom"
 * field does, so existing validation (hooks/meteoReducer.ts, canLoadLayer)
 * applies unchanged regardless of how the value was entered.
 */

export type MaxAgePresetKey = 'exact' | '15m' | '30m' | '1h' | 'custom'

export interface MaxAgePreset {
  key: MaxAgePresetKey
  label: string
  /** Seconds this preset sets `maxAgeSecondsInput` to; `null` for "Custom",
   * which leaves the current value as-is and reveals the number input. */
  seconds: number | null
}

export const MAX_AGE_PRESETS: readonly MaxAgePreset[] = [
  { key: 'exact', label: 'Exact', seconds: 0 },
  { key: '15m', label: '15 min', seconds: 15 * 60 },
  { key: '30m', label: '30 min', seconds: 30 * 60 },
  { key: '1h', label: '1 h', seconds: 60 * 60 },
  { key: 'custom', label: 'Custom', seconds: null },
]

/**
 * Which preset `maxAgeSecondsInput` currently matches exactly; `'custom'`
 * when it does not match any fixed preset, including an empty or
 * unparsable value - never guesses.
 */
export function presetKeyFor(maxAgeSecondsInput: string): MaxAgePresetKey {
  const trimmed = maxAgeSecondsInput.trim()
  if (trimmed === '') {
    return 'custom'
  }
  const value = Number(trimmed)
  if (!Number.isFinite(value)) {
    return 'custom'
  }
  const match = MAX_AGE_PRESETS.find((preset) => preset.seconds === value)
  return match ? match.key : 'custom'
}
