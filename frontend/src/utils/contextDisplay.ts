/**
 * Plain-language description of an observation's measurement context
 * (temporal processing and level - see types/meteo.ts, `ContextOut`), so an
 * accumulation, mean or extreme is never presented as an instantaneous
 * value, and an undocumented height is said to be undocumented.
 */
import type { ContextOut, LayerFeature } from '../types/meteo'
import { formatDisplayValue } from './unitDisplay'
import { formatDurationSeconds } from './utcTime'

const STATISTIC_LABELS: Record<'sum' | 'mean' | 'min' | 'max', string> = {
  sum: 'Accumulated',
  mean: 'Mean',
  min: 'Minimum',
  max: 'Maximum',
}

function describeProcessing(context: ContextOut): string {
  if (context.processing === 'instant') {
    return 'Instantaneous'
  }
  if (context.processing === 'unknown' || context.period_seconds === null) {
    return 'Temporal processing not documented'
  }
  return `${STATISTIC_LABELS[context.processing]} over ${formatDurationSeconds(context.period_seconds)} ending at the observed time`
}

function describeLevel(context: ContextOut): string {
  switch (context.level_type) {
    case 'height_above_ground':
      return context.level_height === null
        ? 'height above ground not documented'
        : `${formatDisplayValue(context.level_height, 1)} m above ground`
    case 'ground_surface':
      return 'at ground surface'
    case 'unknown':
      return 'measurement height not documented'
  }
}

/** e.g. "Instantaneous, 2 m above ground" or "Accumulated over 15 min
 * ending at the observed time, at ground surface". */
export function describeContext(context: ContextOut): string {
  return `${describeProcessing(context)}, ${describeLevel(context)}`
}

export interface ContextCount {
  context: ContextOut
  stations: number
}

/** Distinct contexts among the loaded features (one feature per station),
 * in order of first appearance - to say when a layer mixes contexts. */
export function summarizeContexts(features: LayerFeature[]): ContextCount[] {
  const byCode = new Map<string, ContextCount>()
  for (const feature of features) {
    const context = feature.properties.context
    const entry = byCode.get(context.code)
    if (entry) {
      entry.stations += 1
    } else {
      byCode.set(context.code, { context, stations: 1 })
    }
  }
  return [...byCode.values()]
}
