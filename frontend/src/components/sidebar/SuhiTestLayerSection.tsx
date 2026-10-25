import { useState } from 'react'

import type { SuhiTestLayersController } from '../../hooks/useSuhiTestLayers'
import { cssGradient } from '../../map/suhiLayer'
import type { SuhiDataKind, SuhiLayerKey, SuhiLayerOut, SuhiTestLayersOut } from '../../types/suhi'
import { LayerSectionHeader } from './LayerSectionHeader'
import { SidebarSection } from './SidebarSection'

const LAYER_LABELS: Record<SuhiLayerKey, string> = {
  observed: 'Observed SUHI (Landsat-derived)',
  predicted: 'Predicted SUHI (Random Forest)',
  error: 'Model error (predicted − observed)',
}

const DATA_KIND_LABELS: Record<SuhiDataKind, string> = {
  derived_observation: 'Derived from a Landsat observation',
  model_output: 'Machine-learning model output',
  model_error: 'Model output minus Landsat-derived value',
}

/** The exporter's unit is a temperature difference in degrees Celsius (equal to kelvin). */
function unitLabel(unit: string): string {
  return unit === 'Celsius difference' ? '°C' : unit
}

function formatSigned(value: number, digits = 2): string {
  const text = Math.abs(value).toFixed(digits)
  return value < 0 ? `−${text}` : value > 0 ? `+${text}` : text
}

function ordinal(value: number): string {
  const n = Math.round(value)
  const suffix = n % 100 >= 11 && n % 100 <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th'
  return `${n}${suffix}`
}

const count = new Intl.NumberFormat('en-GB')

/** Single-scene SUHI experiment: spatial-test pixels only, never a full-scene prediction. */
export function SuhiTestLayerSection({ controller: c }: { controller: SuhiTestLayersController }) {
  const [expanded, setExpanded] = useState(true)
  return (
    <SidebarSection title="SUHI experiment (Landsat)">
      <LayerSectionHeader name="SUHI spatial test" isVisible={c.visible} onVisibleChange={c.setVisible}
        isExpanded={expanded} onToggleExpanded={() => setExpanded(!expanded)} />
      <p className="suhi__badge">Spatial test pixels only</p>
      {c.loading && <p className="status status--loading">Loading SUHI layers…</p>}
      {c.error && (
        <p className="status status--error" role="alert">
          {c.error} <button type="button" className="button" onClick={c.retry}>Retry</button>
        </p>
      )}
      {expanded && c.metadata && c.activeLayer && <Controls controller={c} metadata={c.metadata} layer={c.activeLayer} />}
    </SidebarSection>
  )
}

function Controls({ controller: c, metadata, layer }: {
  controller: SuhiTestLayersController; metadata: SuhiTestLayersOut; layer: SuhiLayerOut
}) {
  const { experiment } = metadata
  const rf = experiment.metrics_spatial_test.random_forest
  const acquired = experiment.acquired_at.slice(0, 16).replace('T', ' ')
  return (
    <>
      <p className="hint">
        Scene {experiment.scene_product_id}, acquired {acquired} UTC. Single-scene experiment: spatial holdout
        within one scene, no temporal validation. SUHI here is a land surface temperature anomaly (LST minus the
        rural median LST, {experiment.rural_reference.toFixed(2)} °C) - not air temperature.
      </p>
      <fieldset className="field">
        <legend className="field__label">Layer</legend>
        {metadata.layers.map((option) => (
          <label key={option.key} className="radio-option">
            <input type="radio" name="suhi-layer" value={option.key} checked={c.layerKey === option.key}
              onChange={() => c.setLayerKey(option.key)} />
            {LAYER_LABELS[option.key]}
          </label>
        ))}
      </fieldset>
      <label className="field field--inline">
        <span className="field__label">Opacity</span>
        <input type="range" className="field__control" min={0} max={100} step={5}
          value={Math.round(c.opacity * 100)} onChange={(event) => c.setOpacity(Number(event.target.value) / 100)} />
        <output>{Math.round(c.opacity * 100)}%</output>
      </label>
      <div className="button-row">
        <button type="button" className="button" onClick={c.fitExtent}>Zoom to extent</button>
      </div>
      {c.visible && c.imageStatus === 'loading' && <p className="status status--loading">Loading image…</p>}
      {c.imageStatus === 'error' && (
        <p className="status status--error" role="alert">
          The layer image could not be loaded. <button type="button" className="button" onClick={c.retry}>Retry</button>
        </p>
      )}
      <SuhiLegend metadata={metadata} layer={layer} />
      {rf && (
        <p className="hint">
          Random Forest on the spatial test ({count.format(experiment.test_pixel_count)} pixels): MAE{' '}
          {rf.mae.toFixed(2)} °C, RMSE {rf.rmse.toFixed(2)} °C, R² {rf.r2.toFixed(2)}. These figures say nothing
          about other dates.
        </p>
      )}
    </>
  )
}

function SuhiLegend({ metadata, layer }: { metadata: SuhiTestLayersOut; layer: SuhiLayerOut }) {
  const scale = layer.colour_scale
  const unit = unitLabel(layer.unit)
  const isError = layer.key === 'error'
  const saturated = scale.saturated_below + scale.saturated_above
  const grid = metadata.analytic_grid
  const cellSize = (grid.bounds[2] - grid.bounds[0]) / grid.shape[1]
  return (
    <div className="legend" aria-label="SUHI legend">
      <p className="legend__title">{LAYER_LABELS[layer.key]} ({unit})</p>
      <p className="hint suhi__kind">{DATA_KIND_LABELS[layer.data_kind]}. {layer.definition}</p>
      <div className="legend__gradient" style={{ background: cssGradient(scale.stops) }} />
      <div className="legend__scale">
        <span>≤ {formatSigned(scale.min)} {unit}</span>
        {scale.kind === 'diverging' && <span>0</span>}
        <span>≥ {formatSigned(scale.max)} {unit}</span>
      </div>
      <p className="hint">
        {isError
          ? `Symmetric diverging scale centred on zero: blue = model below the Landsat-derived value, red = above. Limits are ± the ${ordinal(scale.percentile)} percentile of |error|.`
          : `Same scale for observed and predicted SUHI. Limits are the ${ordinal(100 - scale.percentile)}–${ordinal(scale.percentile)} percentiles of their pooled test values.`}{' '}
        Values beyond the limits are drawn with the end colour (saturated, not removed): {count.format(saturated)} of{' '}
        {count.format(layer.pixel_count)} pixels. Data range {formatSigned(layer.statistics.min)} to{' '}
        {formatSigned(layer.statistics.max)} {unit}, mean {formatSigned(layer.statistics.mean)} {unit}.
      </p>
      <p className="hint">
        Transparent: not a spatial-test pixel (no data), never zero. Display image resampled ({metadata.display.resampling})
        to {metadata.display.crs}; analytic GeoTIFFs stay on the {grid.crs} {cellSize.toFixed(0)} m grid.
      </p>
    </div>
  )
}
