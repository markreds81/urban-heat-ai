/**
 * Contracts of the read-only map collections API (backend/app/schemas/maps.py).
 *
 * A collection is one file-based map export: `lst-sentinel3` (main: LST and
 * SUHI estimated by model M1) or `suhi-ab` (exploratory A + B maps of the
 * Landsat dates). Layers, grid and values use the SUHI map contracts
 * (types/suhi.ts): 100 m cells in EPSG:32632, integer hundredths of °C.
 */
import type { SuhiLayerKind, SuhiMapLayer } from './suhi'

export type MapCollectionRole = 'main' | 'exploratory'

export interface MapCollectionSummary {
  id: string
  title: string
  role: MapCollectionRole
  available: boolean
  /** Why the collection cannot be served; null when available. */
  detail: string | null
}

export interface MapDateValue {
  id: string
  label: string
  unit: string
  value: number | null
  /** True when the sign is meaningful (shown with + or −). */
  signed: boolean
}

export type Season = 'winter' | 'spring' | 'summer' | 'autumn'

export interface MapCollectionDate {
  date: string
  observed_at: string
  /** True when Landsat observed this date; false: every LST/SUHI value is a model estimate. */
  landsat_observed: boolean
  season: Season
  cells: number
  layers: string[]
  warnings: string[]
  values: MapDateValue[]
}

export interface MapCollectionIndex {
  id: string
  title: string
  role: MapCollectionRole
  description: string
  created_at: string
  value_scale: number
  layers: SuhiMapLayer[]
  dates: MapCollectionDate[]
  /** Explanation shown next to a layer of each kind. */
  kind_notes: Partial<Record<SuhiLayerKind, string>>
  limits: string[]
}
