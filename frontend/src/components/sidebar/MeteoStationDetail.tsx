import { formatContextLabel } from '../../api/context'
import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import { formatDurationSeconds, formatUtc } from '../../utils/utcTime'
import { SidebarSection } from './SidebarSection'

interface MeteoStationDetailProps {
  controller: MeteoLayerController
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
 * layer. Only rendered while a station is selected; the controller clears
 * the selection itself when the underlying layer is reloaded and the
 * station is no longer present, so this never shows a stale observation.
 */
export function MeteoStationDetail({ controller }: MeteoStationDetailProps) {
  const station = controller.selectedStation
  if (!station) {
    return null
  }

  const unit = station.unit_code ?? 'unit unavailable'

  return (
    <SidebarSection title="Station detail">
      <div className="button-row">
        <button type="button" className="button" onClick={() => controller.selectStation(null)}>
          Close
        </button>
      </div>
      <dl className="property-list">
        <Property label="Station" value={`${station.station_name} (#${station.station_pkid})`} />
        <Property label="Source / network" value={`${station.source} / ${station.network}`} />
        <Property label="Variable" value={`${station.variable_name ?? station.variable_code} (${station.variable_code})`} />
        <Property label="Value" value={`${formatValue(station.value)} ${unit}`} />
        <Property label="Observed at (UTC)" value={formatUtc(station.observed_at)} />
        <Property label="Age at requested instant" value={formatDurationSeconds(station.age_seconds)} />
        <Property label="Context" value={formatContextLabel(station.context)} />
        <Property label="Reliability" value={formatReliability(station.reliable)} />
      </dl>
    </SidebarSection>
  )
}

function formatValue(value: number): string {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value)
}
