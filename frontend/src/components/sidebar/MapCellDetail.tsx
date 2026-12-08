import { Fragment } from 'react'

import type { MapCellDetail as MapCellDetailData, MapCellLayerValue, MapCellUnavailable } from '../../hooks/useSuhiMaps'
import { formatCelsius, formatLonLat } from '../../utils/format'
import { KIND_GROUPS } from './mapLayerKinds'
import { SidebarSection } from './SidebarSection'

function formatValue({ layer, value }: MapCellLayerValue): string {
  const signed = layer.palette === 'diverging'
  if (layer.unit === '°C') return formatCelsius(value, signed)
  if (value === null || !Number.isFinite(value)) return '—'
  return `${signed && value > 0 ? '+' : ''}${value.toFixed(2)} ${layer.unit}`
}

const UNAVAILABLE_TEXT: Record<MapCellUnavailable, string> = {
  'no-maps': 'The thermal maps of the selected collection and day are not loaded.',
  'outside-grid': 'This point is outside the grid of the selected map collection.',
}

interface MapCellDetailProps {
  cell: MapCellDetailData | null
  unavailable: MapCellUnavailable | null
  onClose: () => void
}

/**
 * Details of one 100 m thermal map cell: every map of the selected day at that
 * cell, grouped as model output, observed, derived or explanation, so it is
 * always clear which values are measurements and which are estimates.
 */
export function MapCellDetail({ cell, unavailable, onClose }: MapCellDetailProps) {
  if (!cell) {
    return (
      <SidebarSection title="Thermal map cell">
        <p className="status status--empty">{UNAVAILABLE_TEXT[unavailable ?? 'no-maps']}</p>
        <button type="button" className="button" onClick={onClose}>Close</button>
      </SidebarSection>
    )
  }
  const { day } = cell
  const source = day.landsat_observed ? `Landsat ${day.observed_at.slice(11, 16)} UTC` : 'model only, no Landsat observation'
  return (
    <SidebarSection title="Thermal map cell">
      <dl className="property-list">
        <div className="property">
          <dt className="property__label">Collection</dt>
          <dd className="property__value">{cell.exploratory && <strong>Exploratory. </strong>}{cell.collectionTitle}</dd>
        </div>
        <div className="property">
          <dt className="property__label">Day</dt>
          <dd className="property__value">{day.date} ({source})</dd>
        </div>
        <div className="property">
          <dt className="property__label">Cell (row/col)</dt>
          <dd className="property__value">{cell.cellRow}/{cell.cellCol}</dd>
        </div>
        <div className="property">
          <dt className="property__label">Centre (EPSG:32632)</dt>
          <dd className="property__value">{cell.centreUtm[0].toFixed(0)} E, {cell.centreUtm[1].toFixed(0)} N m</dd>
        </div>
        <div className="property">
          <dt className="property__label">Centre (EPSG:4326)</dt>
          <dd className="property__value">{formatLonLat(cell.centreLonLat)}</dd>
        </div>
      </dl>
      {day.warnings.length > 0 && (
        <ul className="hint" role="status" aria-label="Warnings for this day">
          {day.warnings.map((w) => <li key={w}>{w}</li>)}
        </ul>
      )}
      {cell.status === 'loading' && <p className="hint">Loading the maps of this day…</p>}
      {cell.error && <p role="alert">{cell.error}</p>}
      {KIND_GROUPS.map((g) => {
        const values = cell.values.filter((v) => v.layer.kind === g.kind)
        if (values.length === 0) return null
        return (
          <Fragment key={g.kind}>
            <h3 className="legend__title">{g.label}</h3>
            <dl className="property-list" aria-label={g.label}>
              {values.map((v) => (
                <div className="property" key={v.layer.id}>
                  <dt className="property__label">
                    {v.layer.label}{v.layer.id === cell.shownLayerId ? ' (on map)' : ''}
                  </dt>
                  <dd className="property__value">{formatValue(v)}</dd>
                </div>
              ))}
            </dl>
            {cell.kindNotes[g.kind] && <p className="hint">{cell.kindNotes[g.kind]}</p>}
          </Fragment>
        )
      })}
      <p className="hint">
        100 m cell. Surface temperature, not air temperature; “—” means no value for this cell on this day, nothing is
        filled. Changing the day or collection in Explore updates these values for the same point.
      </p>
      <button type="button" className="button" onClick={onClose}>Close</button>
    </SidebarSection>
  )
}
