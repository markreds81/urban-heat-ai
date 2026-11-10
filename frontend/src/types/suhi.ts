/**
 * Contracts of the read-only SUHI map API (backend/app/schemas/suhi.py).
 *
 * Grid: fixed 100 m cells in EPSG:32632 (UTM zone 32N), row 0 at the northern
 * edge. Values are integer hundredths of a degree Celsius (`scale` = 0.01);
 * `null` means no value for that cell on that date.
 */

/**
 * observed: satellite measurement; derived: computed from observations;
 * model: prediction; explanation: SHAP contribution to the prediction.
 */
export type SuhiLayerKind = 'observed' | 'derived' | 'model' | 'explanation'

export type SuhiPalette = 'diverging' | 'sequential'

export interface SuhiMapLayer {
  id: string
  label: string
  kind: SuhiLayerKind
  palette: SuhiPalette
  description: string
  unit: string
  /** Suggested colour range shared by every date, in `unit`. */
  range: [number, number]
}

export interface SuhiMapDate {
  date: string
  observed_at: string
  landsat_extraction_id: number
  cells: number
  /** °C: median LST of valid municipal cells. */
  municipal_median: number
  /** °C: adopted rural reference LST; null when not defined for this date. */
  rural_temperature: number | null
  /** °C: municipal median minus rural reference. */
  b_observed: number | null
  b_predicted: number | null
  urban_suhi_observed: number | null
  /** °C: mean absolute error of the predicted anomaly A on this date. */
  a_mae: number
  layers: string[]
}

export interface SuhiMapsIndex {
  version: string
  created_at: string
  target: string
  rural_reference: string
  model_maps: string
  b_model: string
  value_scale: number
  layers: SuhiMapLayer[]
  dates: SuhiMapDate[]
  limits: string[]
}

export interface SuhiMapGrid {
  srid: 32632
  cell_size: number
  /** [xmin, ymin, xmax, ymax] in EPSG:32632 metres. */
  bounds: [number, number, number, number]
  /** [rows, cols] */
  shape: [number, number]
  row_origin: 'north'
  iy: number[]
  ix: number[]
  cell_row: number[]
  cell_col: number[]
}

export interface SuhiLayerValues {
  date: string
  layer: SuhiMapLayer
  scale: number
  /** One entry per grid cell, in `SuhiMapGrid` order. */
  values: (number | null)[]
}
