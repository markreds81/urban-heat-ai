import { Fragment, useState } from 'react'

import { formatDateValue, type SuhiMapsController } from '../../hooks/useSuhiMaps'
import { paletteGradientCss } from '../../map/suhiLayer'
import type { MapCollectionDate } from '../../types/maps'
import type { SuhiLayerKind } from '../../types/suhi'
import { formatCelsius } from '../../utils/format'
import { LayerSectionHeader } from './LayerSectionHeader'
import { SidebarSection } from './SidebarSection'

const KIND_GROUPS: { kind: SuhiLayerKind; label: string }[] = [
  { kind: 'model', label: 'Model output' },
  { kind: 'observed', label: 'Observed' },
  { kind: 'derived', label: 'Derived from observations' },
  { kind: 'explanation', label: 'Explanation (SHAP)' },
]

function dateLabel(d: MapCollectionDate): string {
  const source = d.landsat_observed ? `Landsat ${d.observed_at.slice(11, 16)} UTC` : 'model only'
  return `${d.date} (${source}${d.season === 'winter' ? ', winter' : ''})`
}

/**
 * Explore-tab section of the thermal maps: collection, day and layer choice,
 * opacity, legend, per-day values and warnings, and the value under the
 * pointer. Every layer is labelled as observed, derived, model output or
 * explanation, and every day says whether Landsat observed it.
 */
export function SuhiMapsSection({ controller: c }: { controller: SuhiMapsController }) {
  const [expanded, setExpanded] = useState(true)
  const note = c.layer ? c.index?.kind_notes[c.layer.kind] : undefined
  const d = c.selectedDate
  return (
    <SidebarSection title="Surface temperature and SUHI">
      <LayerSectionHeader name="Thermal maps" isVisible={c.visible} onVisibleChange={c.setVisible}
        isExpanded={expanded} onToggleExpanded={() => setExpanded(!expanded)} />
      {c.visible && c.loading && <p className="hint">Loading maps…</p>}
      {c.error && <p role="alert">{c.error} <button type="button" className="button" onClick={c.retry}>Retry</button></p>}
      {expanded && c.collections.length > 0 && (
        <label className="field">
          <span className="field__label">Map collection</span>
          <select className="field__control" value={c.collectionId ?? ''} onChange={(e) => c.selectCollection(e.target.value)}>
            {c.collections.map((x) => (
              <option key={x.id} value={x.id} disabled={!x.available}>
                {x.title}{x.available ? '' : ' (not available)'}
              </option>
            ))}
          </select>
        </label>
      )}
      {expanded && c.index && <>
        <p className="hint">
          {c.index.role === 'exploratory' && <strong>Exploratory analysis. </strong>}
          {c.index.description}
        </p>
        <label className="field">
          <span className="field__label">Day</span>
          <select className="field__control" value={c.date ?? ''} onChange={(e) => c.setDate(e.target.value)}>
            {c.dates.map((x) => <option key={x.date} value={x.date}>{dateLabel(x)}</option>)}
          </select>
        </label>
        {d && d.warnings.length > 0 && (
          <ul className="hint" role="status" aria-label="Warnings for this day">
            {d.warnings.map((w) => <li key={w}>{w}</li>)}
          </ul>
        )}
        <label className="field">
          <span className="field__label">Map</span>
          <select className="field__control" value={c.layerId} onChange={(e) => c.setLayerId(e.target.value)}>
            {KIND_GROUPS.map((g) => {
              const layers = c.layers.filter((l) => l.kind === g.kind)
              return layers.length === 0 ? null : (
                <optgroup key={g.kind} label={g.label}>
                  {layers.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
                </optgroup>
              )
            })}
          </select>
        </label>
        {c.layer && <p className="hint">{c.layer.description} {note}</p>}
        {!c.layerAvailable && d && <p className="hint" role="status">This map is not available for {d.date}.</p>}
        {c.valuesError && <p role="alert">{c.valuesError}</p>}
        {c.loadingValues && <p className="hint">Loading map…</p>}
        <label className="field field--inline">
          <span className="field__label">Opacity</span>
          <input className="field__control" type="range" min={0.2} max={1} step={0.05} value={c.opacity}
            onChange={(e) => c.setOpacity(Number(e.target.value))} aria-label="Thermal map opacity" />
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
              Colours are clamped to this range, shared by every day
              {c.layer.kind === 'explanation' ? ' and by every SHAP group, so their intensities are comparable' : ''}.
              Empty cells: no valid input or incomplete predictors; nothing is filled.
            </p>
          </div>
        )}
        <p className="hint" aria-live="polite">
          {c.cursor ? <>Value at pointer: <strong>{formatCelsius(c.cursor.value, true)}</strong> (cell {c.cursor.cellRow}/{c.cursor.cellCol})</>
            : 'Move the pointer over the map to read a cell value.'}
        </p>
        {d && d.values.length > 0 && (
          <dl className="property-list" aria-label="Day values">
            {d.values.map((v) => <Fragment key={v.id}>
              <dt>{v.label}</dt><dd>{formatDateValue(v)}</dd>
            </Fragment>)}
          </dl>
        )}
        <details>
          <summary className="hint">Limits</summary>
          <ul className="hint">{c.index.limits.map((l) => <li key={l}>{l}</li>)}</ul>
        </details>
        <p className="hint">Surface temperature, not air temperature. SUHI = LST minus the adopted rural reference of the same day.</p>
      </>}
    </SidebarSection>
  )
}
