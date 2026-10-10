import { X } from 'lucide-react'

import type { LayerFeature } from '../../types/meteo'
import { describeContext } from '../../utils/contextDisplay'
import { formatLonLat } from '../../utils/format'
import { NOT_AVAILABLE, formatDisplayValue, formatMeasurement } from '../../utils/unitDisplay'
import { formatDurationSeconds, formatUtc } from '../../utils/utcTime'
import { SidebarSection } from './SidebarSection'
import { StationObservationSection } from './StationObservationSection'

interface MeteoStationDetailProps {
  /** The inspected station's feature from the applied layer load. */
  station: LayerFeature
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

/**
 * Detail of the station selected by clicking a point on the observations
 * layer, in the Details tab. Purely presentational: which station (if any)
 * to show, and closing/reopening it, are decided by the caller (see
 * hooks/useMapSelection.ts) - this never reads selection state itself, so
 * it never shows a stale observation for a station no longer loaded.
 *
 * Every value comes straight from the applied layer response: the
 * measurement is shown in the unit the backend reported (no conversion),
 * and an absent attribute is reported as such, never filled in. All
 * timestamps are shown in UTC, and labelled so.
 */
export function MeteoStationDetail({ station, onClose }: MeteoStationDetailProps) {
  const properties = station.properties
  const elevation =
    properties.station_elevation === null ? NOT_AVAILABLE : `${formatDisplayValue(properties.station_elevation, 1)} m`

  return (
    <SidebarSection title="Station detail">
      <div className="button-row">
        <button type="button" className="button" onClick={onClose}>
          <X size={16} aria-hidden="true" />
          Close
        </button>
      </div>
      <dl className="property-list">
        <Property label="Station" value={properties.station_display_name} />
        <Property label="Station code" value={properties.station_code} />
        <Property label="Source" value={`${properties.source.display_name} (${properties.source.code})`} />
        <Property label="Network" value={`${properties.network.display_name} (${properties.network.code})`} />
        <Property label="Elevation" value={elevation} />
        <Property label="Coordinates (lon, lat, EPSG:4326)" value={formatLonLat(station.geometry.coordinates)} />
        <Property label="Variable" value={`${properties.variable_display_name} (${properties.unit})`} />
        <Property label="Value" value={formatMeasurement(properties.value, properties.unit)} />
        <Property label="Measurement context" value={describeContext(properties.context)} />
        <Property label="Observed at (UTC)" value={formatUtc(properties.observed_at)} />
        <Property
          label="Registered by the source at (UTC)"
          value={properties.registered_at === null ? NOT_AVAILABLE : formatUtc(properties.registered_at)}
        />
        <Property label="Age at requested instant" value={formatDurationSeconds(properties.age_seconds)} />
      </dl>
      <StationObservationSection
        key={`${properties.station_pkid}-${properties.variable_code}`}
        station={properties}
      />
    </SidebarSection>
  )
}
