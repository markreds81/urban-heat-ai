import { useState } from 'react'

import type { SuhiMapsController } from '../../hooks/useSuhiMaps'
import { paletteGradientCss } from '../../map/suhiLayer'
import type { SuhiLayerKind } from '../../types/suhi'
import { formatCelsius } from '../../utils/format'
import { LayerSectionHeader } from './LayerSectionHeader'
import { SidebarSection } from './SidebarSection'

const KIND_GROUPS: { kind: SuhiLayerKind; label: string; note: string }[] = [
  { kind: 'observed', label: 'Observed', note: 'Satellite observation (Landsat, daytime overpass).' },
  { kind: 'derived', label: 'Derived from observations',
    note: 'Computed from Landsat observations; no model involved.' },
  { kind: 'model', label: 'Model output',
    note: 'Model output: this date was held out of training (the same places on other dates were not).' },
  { kind: 'explanation', label: 'Explanation (SHAP)',
    note: 'SHAP contribution of this feature group to the predicted anomaly A. Associations, not causal effects.' },
]

/**
 * Explore-tab section of the SUHI maps: date and layer choice, opacity,
 * legend, per-date scene values (B) and the value under the pointer. Every
 * layer is labelled as observed, derived, model output or explanation.
 */
export function SuhiMapsSection({ controller: c }: { controller: SuhiMapsController }) {
  const [expanded, setExpanded] = useState(true)
  const kind = KIND_GROUPS.find((g) => g.kind === c.layer?.kind)
  const d = c.selectedDate
  return (
    <SidebarSection title="Surface urban heat island">
      <LayerSectionHeader name="SUHI maps (A, B, SHAP)" isVisible={c.visible} onVisibleChange={c.setVisible}
        isExpanded={expanded} onToggleExpanded={() => setExpanded(!expanded)} />
      {c.visible && c.loading && <p className="hint">Loading SUHI maps…</p>}
      {c.error && <p role="alert">{c.error} <button type="button" className="button" onClick={c.retry}>Retry</button></p>}
      {expanded && c.index && <>
        <label className="field">
          <span className="field__label">Landsat acquisition</span>
          <select className="field__control" value={c.date ?? ''} onChange={(e) => c.setDate(e.target.value)}>
            {c.dates.map((x) => <option key={x.date} value={x.date}>{x.date} ({x.observed_at.slice(11, 16)} UTC)</option>)}
          </select>
        </label>
        <label className="field">
          <span className="field__label">Map</span>
          <select className="field__control" value={c.layerId} onChange={(e) => c.setLayerId(e.target.value)}>
            {KIND_GROUPS.map((g) => (
              <optgroup key={g.kind} label={g.label}>
                {c.layers.filter((l) => l.kind === g.kind).map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
              </optgroup>
            ))}
          </select>
        </label>
        {c.layer && <p className="hint">{c.layer.description} {kind?.note}</p>}
        {!c.layerAvailable && d && <p className="hint" role="status">This map is not available for {d.date} (no rural reference for this acquisition).</p>}
        {c.valuesError && <p role="alert">{c.valuesError}</p>}
        {c.loadingValues && <p className="hint">Loading map…</p>}
        <label className="field field--inline">
          <span className="field__label">Opacity</span>
          <input className="field__control" type="range" min={0.2} max={1} step={0.05} value={c.opacity}
            onChange={(e) => c.setOpacity(Number(e.target.value))} aria-label="SUHI map opacity" />
        </label>
        {c.layer && c.displayRange && (
          <div className="legend">
            <p className="legend__title">{c.layer.label} ({c.layer.unit})</p>
            <div className="legend__gradient" style={{ background: paletteGradientCss(c.layer.palette) }} />
            <div className="legend__scale">
              <span>{c.displayRange[0]}</span>
              {c.layer.palette === 'diverging' && <span>0</span>}
              <span>{c.displayRange[1]}</span>
            </div>
            <p className="hint">
              Colours are clamped to this range, shared by every date
              {c.layer.kind === 'explanation' ? ' and by every SHAP group, so their intensities are comparable' : ''}.
              Empty cells: no valid Landsat LST or incomplete predictors.
            </p>
          </div>
        )}
        <p className="hint" aria-live="polite">
          {c.cursor ? <>Value at pointer: <strong>{formatCelsius(c.cursor.value, true)}</strong> (cell {c.cursor.cellRow}/{c.cursor.cellCol})</>
            : 'Move the pointer over the map to read a cell value.'}
        </p>
        {d && (
          <dl className="property-list" aria-label="Scene values">
            <dt>Municipal median LST</dt><dd>{formatCelsius(d.municipal_median)}</dd>
            <dt>Rural reference LST</dt><dd>{formatCelsius(d.rural_temperature)}</dd>
            <dt>Scene intensity B (observed)</dt><dd>{formatCelsius(d.b_observed, true)}</dd>
            <dt>Scene intensity B (model)</dt><dd>{formatCelsius(d.b_predicted, true)}</dd>
            <dt>Urban-polygon SUHI (observed)</dt><dd>{formatCelsius(d.urban_suhi_observed, true)}</dd>
            <dt>Error of model A on this date (MAE)</dt><dd>{formatCelsius(d.a_mae)}</dd>
          </dl>
        )}
        <p className="hint">SUHI = A + B: A is the anomaly from the municipal median, B the municipal median minus the adopted rural reference. Surface temperature, not air temperature.</p>
      </>}
    </SidebarSection>
  )
}
