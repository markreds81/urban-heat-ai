/**
 * Serialization for the measurement-context query parameters shared by
 * `/stations/{pkid}/observations` and `/layers/observations` (see
 * backend/README.md, "Measurement context: omitted vs. explicit `null` vs.
 * a value"). A field is one of three states, never conflated:
 *
 * - omitted from the query string: no filter (not used for the layer,
 *   which requires every field explicitly);
 * - the literal string `"null"`: the column/element is SQL NULL;
 * - any other value, including `"0"`: an exact match.
 *
 * `value === null ? 'null' : String(value)` is used throughout instead of
 * `value || 'null'` specifically because `0` is a real, common context
 * value (e.g. a `timerange` accumulation-period element) and must never be
 * treated as falsy/absent.
 */
import type { ObservationContext } from '../types/meteo'

function contextFieldParam(value: number | null): string {
  return value === null ? 'null' : String(value)
}

/** Appends the five context fields the layer endpoint requires explicitly. */
export function appendContextParams(params: URLSearchParams, context: ObservationContext): void {
  params.set('level_type', contextFieldParam(context.level_type))
  params.set('level_value', contextFieldParam(context.level_value))
  params.set('level_type2', contextFieldParam(context.level_type2))
  params.set('level_value2', contextFieldParam(context.level_value2))
  params.set(
    'timerange',
    context.timerange === null ? 'null' : context.timerange.map(contextFieldParam).join(','),
  )
}

/**
 * Stable, deterministic key identifying a context among the ones returned
 * by `/availability`, for use as a React list/select key. Not sent to the
 * backend; only `appendContextParams` builds the actual query.
 */
export function contextKey(context: ObservationContext): string {
  return JSON.stringify([
    context.level_type,
    context.level_value,
    context.level_type2,
    context.level_value2,
    context.timerange,
  ])
}

/**
 * Human-readable label reporting the original field values as-is. Does not
 * interpret level codes or timerange indicators (no verified source for
 * that in this sprint - see AGENTS.md, "Do not invent scientific results").
 */
export function formatContextLabel(context: ObservationContext): string {
  const field = (value: number | null): string => (value === null ? '—' : String(value))
  const timerange =
    context.timerange === null
      ? '—'
      : `[${context.timerange.map(field).join(', ')}]`
  return (
    `level_type: ${field(context.level_type)} · level_value: ${field(context.level_value)} · ` +
    `level_type2: ${field(context.level_type2)} · level_value2: ${field(context.level_value2)} · ` +
    `timerange: ${timerange}`
  )
}
