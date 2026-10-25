/**
 * Contract of GET /api/v1/suhi/test-layers (backend/app/schemas/suhi.py).
 *
 * Every value describes the spatial-test pixels of one Landsat scene only.
 * SUHI here is a land surface temperature anomaly (LST minus the median LST
 * of rural reference pixels), never an air temperature.
 */

export type SuhiLayerKey = 'observed' | 'predicted' | 'error'

/** Derived from a Landsat observation, model output, or model output minus derived observation. */
export type SuhiDataKind = 'derived_observation' | 'model_output' | 'model_error'

export interface SuhiMetrics {
  mae: number
  rmse: number
  r2: number
}

export interface SuhiColourScale {
  kind: 'sequential' | 'diverging'
  /** Equally spaced hex colours, interpolated linearly in sRGB. */
  stops: string[]
  /** Colour limits: values beyond saturate to the end colours, they are not removed. */
  min: number
  max: number
  percentile: number
  saturated_below: number
  saturated_above: number
}

export interface SuhiLayerOut {
  key: SuhiLayerKey
  data_kind: SuhiDataKind
  definition: string
  /** 'Celsius difference' for every layer. */
  unit: string
  pixel_count: number
  statistics: { min: number; max: number; mean: number }
  colour_scale: SuhiColourScale
  /** Path relative to the API base URL; an RGBA PNG in EPSG:3857. */
  image_url: string
}

export interface SuhiTestLayersOut {
  created_at: string
  experiment: {
    run: string
    scene_product_id: string
    scene_date: string
    acquired_at: string
    model: string
    split: string
    rural_reference: number
    rural_reference_unit: string
    test_pixel_count: number
    metrics_spatial_test: Record<string, SuhiMetrics>
    limitations: string[]
  }
  analytic_grid: {
    crs: string
    shape: [number, number]
    bounds: [number, number, number, number]
    bounds_epsg4326: [number, number, number, number]
  }
  display: {
    crs: 'EPSG:3857'
    /** [minX, minY, maxX, maxY] in EPSG:3857 metres. */
    extent: [number, number, number, number]
    width: number
    height: number
    resampling: string
  }
  parameters: { saturation_percentile: number; colour_limits: string }
  layers: SuhiLayerOut[]
}
