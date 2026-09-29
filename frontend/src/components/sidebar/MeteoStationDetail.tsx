import { X } from 'lucide-react'

import { contextKey, formatContextLabel } from '../../api/context'
import type { LayerFeatureProperties } from '../../types/meteo'
import { displayValueFor, formatDisplayValue } from '../../utils/unitDisplay'
import { formatDurationSeconds, formatUtc } from '../../utils/utcTime'
import { SidebarSection } from './SidebarSection'
import { StationObservationSection } from './StationObservationSection'

interface MeteoStationDetailProps {
  station: LayerFeatureProperties
  onClose: () => void
}

function Property({ label, value }: { label: string; value: string }) {
  return (
    <div className="property">
      <dt className="property__label">{label}</dt>
      <dd className="property__value">{value}</dd>
    </div>
  )
}

function formatReliability(reliable: boolean | null): string {
  if (reliable === true) {
    return 'Reliable'
  }
  if (reliable === false) {
    return 'Not reliable'
  }
  return 'Unknown'
}

/**
 * Detail of the station selected by clicking a point on the observations
 * layer, in the Details tab. Purely presentational: which station (if any)
 * to show, and closing/reopening it, are decided by the caller (see
 * hooks/useMapSelection.ts) - this never reads selection state itself, so
 * it never shows a stale observation for a station no longer loaded.
 * Name/value/unit/timestamp come first, as the most identifying facts.
 */
export function MeteoStationDetail({ station, onClose }: MeteoStationDetailProps) {
  const displayed = displayValueFor(station.variable_code, station.value, station.unit_code)

  return (
    <SidebarSection title="Station detail">
      <div className="button-row">
        <button type="button" className="button" onClick={onClose}>
          <X size={16} aria-hidden="true" />
          Close
        </button>
      </div>
      <dl className="property-list">
        <Property label="Station" value={`${station.station_display_name} (#${station.station_pkid})`} />
        <Property label="Value" value={`${formatDisplayValue(displayed.value)} ${displayed.unitSymbol}`} />
        <Property label="Observed at (UTC)" value={formatUtc(station.observed_at)} />
        <Property label="Source / network" value={`${station.source} / ${station.network}`} />
        <Property label="Variable" value={`${station.variable_name ?? station.variable_code} (${station.variable_code})`} />
        <Property label="Age at requested instant" value={formatDurationSeconds(station.age_seconds)} />
        <Property label="Context" value={formatContextLabel(station.context)} />
        <Property label="Reliability" value={formatReliability(station.reliable)} />
      </dl>
      <StationObservationSection
        key={`${station.station_pkid}-${station.variable_code}-${contextKey(station.context)}`}
        station={station}
      />
    </SidebarSection>
  )
}
